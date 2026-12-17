"""The battle simulation. The rules run in Rust (rust/core, float32), built
into ``armiesgame._core``; this module is its Python face.

All units act on the state at the start of a tick, and damage from one tick
is summed and applied at the end, so the order units are stored in never
decides who strikes first. Battles are fully deterministic and bit-identical
on every platform (native and WebAssembly), and mirror symmetry is exact: an
army against its own left/right mirror image always ends in a draw.
Positions are kept relative to the arena centre (`cpos`), so mirroring is a
sign flip on x; starting x is snapped to a 1/1024 grid so `width - x`
deployments mirror exactly too.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import numpy as np

from .. import _core
from .config import BLUE, RED, BattleConfig
from .deployment import Deployment
from .terrain import DEALT_MULT, IMPASSABLE, NUM_TERRAINS, RANGED_TAKEN_MULT, SPEED_MULT, Terrain
from .units import BONUS, COST, HP, NUM_TYPES, UNIT_TYPES

GRID = 1024  # starting x is snapped to multiples of 1/GRID


@dataclass(frozen=True)
class BattleResult:
    winner: int | None  # BLUE, RED, or None for a draw (timeout or mutual wipe-out)
    ticks: int
    seconds: float
    initial_value: tuple[int, int]  # total unit cost fielded per side
    remaining_value: tuple[int, int]  # cost of surviving units per side
    survivors: tuple[int, int]
    remaining_hp: tuple[float, float]
    damage_dealt: tuple[float, float]

    def to_dict(self) -> dict:
        """JSON-friendly: winner is "blue", "red" or null (a draw)."""
        return {
            "winner": {BLUE: "blue", RED: "red"}.get(self.winner),
            "ticks": self.ticks,
            "seconds": round(self.seconds, 2),
            "initial_value": {"blue": self.initial_value[0], "red": self.initial_value[1]},
            "remaining_value": {"blue": self.remaining_value[0], "red": self.remaining_value[1]},
            "survivors": {"blue": self.survivors[0], "red": self.survivors[1]},
            "remaining_hp": {"blue": self.remaining_hp[0], "red": self.remaining_hp[1]},
            "damage_dealt": {"blue": self.damage_dealt[0], "red": self.damage_dealt[1]},
        }

    def to_json(self, **kwargs) -> str:
        return json.dumps(self.to_dict(), **kwargs)

    def margin(self, team: int = BLUE) -> float:
        """Share of the starting value lost by the enemy minus share lost by `team`, in [-1, 1]."""
        other = 1 - team
        lost = [1 - self.remaining_value[t] / max(self.initial_value[t], 1) for t in (0, 1)]
        return lost[other] - lost[team]


def rules_vector(config: BattleConfig | None = None) -> list[float]:
    """Everything the Rust core needs to know about the rules, as one flat list
    (layout in rust/core/src/rules.rs). The browser gets the same list."""
    c = config or BattleConfig()
    v = [c.width, c.height, c.dt, c.max_ticks, c.hold_leash, c.stall_seconds, c.separation]
    for u in UNIT_TYPES:
        v += [u.hp, u.damage, u.attack_interval, u.range, u.speed, u.radius, float(u.ranged),
              u.projectile_speed, u.cost]
    v += BONUS.ravel().tolist()
    for g in range(NUM_TERRAINS):
        v += [float(IMPASSABLE[g]), *SPEED_MULT[g].tolist(), *DEALT_MULT[g].tolist(), float(RANGED_TAKEN_MULT[g])]
    assert len(v) == _core.RULES_LEN and NUM_TYPES == 4
    return [float(x) for x in v]


def units_vector(dep: Deployment) -> list[float]:
    """Rows of type, x, y, order, hold_time (inf = forever), flattened."""
    return np.column_stack([dep.types, dep.xy, dep.orders, dep.hold_times]).astype(np.float64).ravel().tolist()


_RULES: dict[BattleConfig, list[float]] = {}


class Battle:
    def __init__(self, blue: Deployment, red: Deployment, config: BattleConfig | None = None,
                 terrain: Terrain | None = None):
        # Fully deterministic: the same deployments and map always give the same battle.
        self.config = c = config or BattleConfig()
        if terrain is None:
            terrain = Terrain.plain(c.width, c.height)
        if terrain.grid.shape != (int(c.width), int(c.height)):
            raise ValueError(f"terrain is {terrain.grid.shape}, arena is {(c.width, c.height)}")
        self.terrain = terrain
        if c not in _RULES:
            _RULES[c] = rules_vector(c)
        w, h = terrain.grid.shape
        self._b = _core.Battle(_RULES[c], units_vector(blue), units_vector(red),
                               np.ascontiguousarray(terrain.grid, dtype=np.uint8).tobytes(), w, h)
        self.n = len(blue) + len(red)
        self.n_blue = len(blue)
        self.half_w = c.width / 2
        self.team = np.concatenate([np.full(len(blue), BLUE), np.full(len(red), RED)]).astype(np.int64)
        self.utype = np.concatenate([blue.types, red.types]).astype(np.int64)
        self.max_hp = HP[self.utype].astype(np.float32)
        self.initial_value = (int(COST[blue.types].sum()), int(COST[red.types].sum()))

    # ------------------------------------------------------------------ state
    # Arrays are copies of the Rust state; changing them changes nothing.

    @property
    def tick(self) -> int:
        return self._b.tick

    @property
    def cpos(self) -> np.ndarray:
        """Positions relative to the arena centre on x (float32, n × 2)."""
        return np.frombuffer(self._b.cpos(), dtype="<f4").reshape(-1, 2).copy()

    @property
    def pos(self) -> np.ndarray:
        """Positions in arena coordinates."""
        return self.cpos + np.array([self.half_w, 0.0], dtype=np.float32)

    @property
    def hp(self) -> np.ndarray:
        return np.frombuffer(self._b.hp(), dtype="<f4").copy()

    @property
    def alive(self) -> np.ndarray:
        return np.frombuffer(self._b.alive(), dtype=np.uint8).astype(bool)

    @property
    def order(self) -> np.ndarray:
        return np.frombuffer(self._b.order(), dtype=np.uint8).astype(np.int64)

    @property
    def cooldown(self) -> np.ndarray:
        return np.frombuffer(self._b.cooldown(), dtype="<f4").copy()

    @property
    def facing(self) -> np.ndarray:
        return np.frombuffer(self._b.facing(), dtype="<f4").copy()

    @property
    def detour(self) -> np.ndarray:
        return np.frombuffer(self._b.detour(), dtype=np.uint8).astype(bool)

    @property
    def projectiles(self) -> np.ndarray:
        """Projectiles in flight: rows of x, y (centre-relative), target, team."""
        return np.frombuffer(self._b.projectiles(), dtype="<f4").reshape(-1, 4).copy()

    @property
    def p_target(self) -> np.ndarray:
        return self.projectiles[:, 2].astype(np.int64)

    @property
    def stall_broken(self) -> bool:
        return self._b.stall_broken

    @property
    def stall_tick(self) -> int | None:
        """Tick at which the stalemate breaker first fired."""
        return self._b.stall_tick

    @property
    def deadlock(self) -> bool:
        return self._b.deadlock

    def alive_count(self, team: int) -> int:
        return self._b.alive_n[team]

    @property
    def done(self) -> bool:
        return self._b.done

    @property
    def winner(self) -> int | None:
        return self._b.winner

    def result(self) -> BattleResult:
        alive, hp = self.alive, self.hp
        per = lambda arr: tuple(arr[alive & (self.team == t)].sum() for t in (BLUE, RED))
        return BattleResult(
            winner=self.winner,
            ticks=self.tick,
            seconds=self.tick * self.config.dt,
            initial_value=self.initial_value,
            remaining_value=tuple(int(v) for v in per(COST[self.utype])),
            survivors=self._b.alive_n,
            remaining_hp=tuple(float(v) for v in per(hp.astype(np.float64))),
            damage_dealt=self._b.damage_dealt,
        )

    def state_hash(self) -> str:
        h = hashlib.sha256()
        for raw in (self._b.cpos(), self._b.hp(), self._b.alive(), self._b.cooldown(), self._b.projectiles()):
            h.update(raw)
        return h.hexdigest()

    def snapshot(self) -> np.ndarray:
        """float32 rows: x, y, hp fraction, type, team, alive, facing, order,
        seconds of hold left (-1 if not on a timed hold)."""
        return np.frombuffer(self._b.snapshot(), dtype="<f4").reshape(-1, _core.SNAP_FIELDS).copy()

    def projectile_snapshot(self) -> np.ndarray:
        """float32 rows: x, y, team."""
        return np.frombuffer(self._b.projectile_snapshot(), dtype="<f4").reshape(-1, 3).copy()

    # ------------------------------------------------------------------- loop

    def run(self) -> BattleResult:
        self._b.run()
        return self.result()

    def step(self, n: int = 1) -> None:
        self._b.step(n)

    def run_chunk(self, k: int, every: int = 2) -> np.ndarray:
        """Step up to k ticks and pack what the page draws (see web_bridge.Session.run_chunk)."""
        return np.frombuffer(self._b.run_chunk(int(k), int(every)), dtype="<f4").copy()
