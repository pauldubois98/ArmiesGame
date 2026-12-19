"""JSON-friendly API over the game, as the page sees it. The page itself runs
the WebAssembly build of the simulation; `tools.webdata` uses this module to
write web/data.json (rules, info, presets, maps) for it."""

from __future__ import annotations

import json

import numpy as np

from .sim import (
    BONUS, MAP_PRESETS, PRESETS, TERRAIN_NAMES, UNIT_TYPES, Battle, BattleConfig, Deployment, Terrain, map_preset,
    preset, random_deployment,
)
from .sim.terrain import DEALT_MULT, IMPASSABLE, RANGED_TAKEN_MULT, SPEED_MULT


class Session:
    def __init__(self) -> None:
        self.config = BattleConfig()
        self.battle: Battle | None = None

    def info(self) -> str:
        c = self.config
        return json.dumps({
            "width": c.width, "height": c.height, "deploy_depth": c.deploy_depth,
            "dt": c.dt, "max_ticks": c.max_ticks, "hold_leash": c.hold_leash,
            "stall_seconds": c.stall_seconds, "bonus": BONUS.tolist(),
            "units": [
                {"name": u.name, "cost": u.cost, "hp": u.hp, "damage": u.damage,
                 "interval": u.attack_interval, "range": u.range, "speed": u.speed,
                 "radius": u.radius, "ranged": u.ranged, "projectile_speed": u.projectile_speed}
                for u in UNIT_TYPES
            ],
            "presets": list(PRESETS),
            "terrains": [
                {"name": name, "impassable": bool(IMPASSABLE[i]), "speed": SPEED_MULT[i].tolist(),
                 "dealt": DEALT_MULT[i].tolist(), "ranged_taken": float(RANGED_TAKEN_MULT[i])}
                for i, name in enumerate(TERRAIN_NAMES)
            ],
            "maps": MAP_PRESETS,
        })

    def map(self, name: str) -> str:
        """A preset map as JSON: a list of rows (top first), one digit per cell."""
        return json.dumps(map_preset(name, int(self.config.width), int(self.config.height)).to_rows())

    def preset(self, name: str, team: int) -> str:
        return json.dumps(preset(name, team, self.config).to_units())

    def random_army(self, budget: int, team: int, seed: int) -> str:
        dep = random_deployment(np.random.default_rng(seed), budget, team, self.config)
        return json.dumps(dep.to_units())

    def start(self, blue_json: str, red_json: str, terrain_json: str | None = None) -> None:
        blue = Deployment.from_units(json.loads(blue_json))
        red = Deployment.from_units(json.loads(red_json))
        terrain = Terrain.from_rows(json.loads(terrain_json)) if terrain_json else None
        self.battle = Battle(blue, red, config=self.config, terrain=terrain)

    def presets(self) -> str:
        """Every preset army for both sides, on cell centres: {name: [blue units, red units]}."""
        return json.dumps({name: [preset(name, t, self.config, cells=True).to_units() for t in (0, 1)]
                           for name in PRESETS})

    def maps(self) -> str:
        """Every preset map: {name: rows}."""
        w, h = int(self.config.width), int(self.config.height)
        return json.dumps({name: map_preset(name, w, h).to_rows() for name in MAP_PRESETS})

    def run_chunk(self, k: int, every: int = 2) -> np.ndarray:
        """Step up to k ticks (fewer if the battle ends) and pack what the page draws.

        A record is kept every `every` ticks and at the end of the battle; the
        page interpolates in between. Each record: the tick number, the number
        of projectiles p, the unit snapshot (units × 9 floats, see
        Battle.snapshot), then the projectiles (p × 3 floats). Returns one flat
        float32 array.
        """
        return self.battle.run_chunk(k, every)

    def step(self, n: int = 1) -> None:
        for _ in range(int(n)):
            self.battle.step()

    def snapshot(self) -> np.ndarray:
        return np.ascontiguousarray(self.battle.snapshot().reshape(-1))

    def projectiles(self) -> np.ndarray:
        return np.ascontiguousarray(self.battle.projectile_snapshot().reshape(-1))

    def status(self) -> str:
        b = self.battle
        r = b.result()
        return json.dumps({
            "tick": b.tick, "seconds": b.tick * self.config.dt, "done": b.done,
            "winner": r.winner, "survivors": r.survivors, "stall_broken": b.stall_broken,
            "stall_tick": b.stall_tick, "units": b.n,
            "initial_value": r.initial_value, "remaining_value": r.remaining_value,
        })

