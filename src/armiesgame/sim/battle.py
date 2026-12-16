"""The battle simulation: a deterministic fixed-timestep loop over numpy arrays.

All units are updated together each tick (structure-of-arrays). Damage
from one tick is summed and applied at the end of the tick, so the
order units are stored in never decides who strikes first.

Mirror symmetry is exact: an army against its own left/right mirror image
always ends in a draw. Positions are kept relative to the arena centre
(`cpos`), so mirroring is a sign flip on x, which floating point does
exactly; starting x is snapped to a 1/1024 grid so `width - x` deployments
mirror exactly too; and every sum over units adds own-team terms first,
then enemy terms, so both sides add the same numbers in the same order.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np

from .config import BLUE, HOLD, MARCH, RED, BattleConfig
from .deployment import Deployment
from .terrain import DEALT_MULT, IMPASSABLE, RANGED_TAKEN_MULT, SPEED_MULT, Terrain
from .units import BONUS, COST, DAMAGE, HP, INTERVAL, MASS, PROJ_SPEED, RADIUS, RANGE, RANGED, SPEED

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

    def margin(self, team: int = BLUE) -> float:
        """Share of the starting value lost by the enemy minus share lost by `team`, in [-1, 1]."""
        other = 1 - team
        lost = [1 - self.remaining_value[t] / max(self.initial_value[t], 1) for t in (0, 1)]
        return lost[other] - lost[team]


class Battle:
    FLOW_EVERY = 30  # ticks between flow-field updates (1.5 s)
    SIGHT_EVERY = 5  # ticks between "is the straight way blocked?" checks (0.25 s)

    def __init__(self, blue: Deployment, red: Deployment, config: BattleConfig | None = None,
                 terrain: Terrain | None = None):
        # Fully deterministic: the same deployments and map always give the same battle.
        self.config = c = config or BattleConfig()
        if terrain is None:
            terrain = Terrain.plain(c.width, c.height)
        if terrain.grid.shape != (int(c.width), int(c.height)):
            raise ValueError(f"terrain is {terrain.grid.shape}, arena is {(c.width, c.height)}")
        self.terrain = terrain
        self._flow: dict[int, tuple[int, np.ndarray]] = {}  # team -> (tick computed, flow directions per cell)
        self.detour = np.zeros(len(blue) + len(red), dtype=bool)  # straight way to the target is blocked
        self.deadlock = False  # nothing can move or fight any more
        dep = blue + red
        n = len(dep)
        self.n = n
        self.n_blue = len(blue)
        self.team = np.concatenate([np.full(len(blue), BLUE), np.full(len(red), RED)]).astype(np.int64)
        self.utype = dep.types.copy()
        self.order = dep.orders.copy()
        self.hold_until = dep.hold_times.copy()  # battle time (s) when a HOLD unit starts to MARCH

        self.half_w = c.width / 2
        cpos = dep.xy.astype(float).copy()
        cpos[:, 0] = np.round((cpos[:, 0] - self.half_w) * GRID) / GRID
        self.cpos = cpos  # positions relative to the arena centre (x only)
        self.radius = RADIUS[self.utype]
        self._clamp_lo = np.column_stack([np.full(n, -self.half_w), np.zeros(n)]) + self.radius[:, None]
        self._clamp_hi = np.column_stack([np.full(n, self.half_w), np.full(n, float(c.height))]) - self.radius[:, None]
        self._clamp_to_arena()
        self.anchor = self.cpos.copy()

        self.max_hp = HP[self.utype]
        self.hp = self.max_hp.copy()
        self.alive = np.ones(n, dtype=bool)
        self.range = RANGE[self.utype]
        self.speed = SPEED[self.utype]
        self.mass = MASS[self.utype]
        self.ranged = RANGED[self.utype]
        self.cooldown = np.zeros(n)  # everyone can strike as soon as an enemy is in range
        self.target = np.full(n, -1, dtype=np.int64)
        self.facing = np.where(self.team == BLUE, 0.0, np.pi)

        # Projectiles in flight (homing; they fizzle if the target dies first).
        self.p_pos = np.zeros((0, 2))
        self.p_target = np.zeros(0, dtype=np.int64)
        self.p_damage = np.zeros(0)
        self.p_speed = np.zeros(0)
        self.p_team = np.zeros(0, dtype=np.int64)

        self.tick = 0
        self.stall_ticks = 0  # consecutive ticks with no movement and no damage
        self.stall_broken = False  # True once HOLD units were ordered to MARCH to break a stalemate
        self.initial_value = (int(COST[blue.types].sum()), int(COST[red.types].sum()))
        self.damage_dealt = np.zeros(2)

        # Cached facts that don't change (or change rarely) during the battle.
        self._obstacles = terrain.has_obstacles
        self._has_timed = bool(np.isfinite(self.hold_until).any())
        self._alive_n = [len(blue), len(red)]

    # ------------------------------------------------------------------ state

    @property
    def pos(self) -> np.ndarray:
        """Unit positions in arena coordinates (a copy)."""
        return self.cpos + np.array([self.half_w, 0.0])

    def alive_count(self, team: int) -> int:
        return self._alive_n[team]

    @property
    def done(self) -> bool:
        return (
            self.tick >= self.config.max_ticks
            or self.deadlock
            or self.alive_count(BLUE) == 0
            or self.alive_count(RED) == 0
        )

    @property
    def winner(self) -> int | None:
        if not self.done:
            return None
        b, r = self.alive_count(BLUE), self.alive_count(RED)
        if b and not r:
            return BLUE
        if r and not b:
            return RED
        return None

    def result(self) -> BattleResult:
        per = lambda arr: tuple(float(arr[self.alive & (self.team == t)].sum()) for t in (BLUE, RED))
        return BattleResult(
            winner=self.winner,
            ticks=self.tick,
            seconds=self.tick * self.config.dt,
            initial_value=self.initial_value,
            remaining_value=tuple(int(v) for v in per(COST[self.utype])),
            survivors=(self.alive_count(BLUE), self.alive_count(RED)),
            remaining_hp=per(self.hp),
            damage_dealt=(float(self.damage_dealt[0]), float(self.damage_dealt[1])),
        )

    def state_hash(self) -> str:
        h = hashlib.sha256()
        for a in (self.cpos, self.hp, self.alive, self.cooldown, self.p_pos):
            h.update(np.ascontiguousarray(a).tobytes())
        return h.hexdigest()

    def snapshot(self) -> np.ndarray:
        """float32 rows: x, y, hp fraction, type, team, alive, facing, order,
        seconds of hold left (-1 if not on a timed hold)."""
        timed = (self.order == HOLD) & np.isfinite(self.hold_until)
        hold_left = np.where(timed, np.maximum(self.hold_until - self.tick * self.config.dt, 0.0), -1.0)
        return np.column_stack(
            [self.pos, self.hp / self.max_hp, self.utype, self.team, self.alive, self.facing, self.order, hold_left]
        ).astype(np.float32)

    def projectile_snapshot(self) -> np.ndarray:
        """float32 rows: x, y, team."""
        return np.column_stack([self.p_pos + np.array([self.half_w, 0.0]), self.p_team]).astype(np.float32).reshape(-1, 3)

    # ------------------------------------------------------------------- loop

    def run(self) -> BattleResult:
        while not self.done:
            self.step()
        return self.result()

    def step(self) -> None:
        if self.done:
            return
        c = self.config
        dt = c.dt
        incoming = np.zeros(self.n)

        # Timed holds that have run out become MARCH orders.
        if self._has_timed:
            expired = (self.order == HOLD) & (self.tick * dt >= self.hold_until - 1e-9)
            self.order[expired] = MARCH

        idx = np.flatnonzero(self.alive)
        m = len(idx)
        nb = self._alive_n[BLUE]  # living blue units come first in idx
        P = self.cpos[idx]
        T = self.team[idx]
        R = self.radius[idx]
        ar = np.arange(m)

        # Pairwise geometry among living units: (dx, dy)[i, j] = P[j] - P[i].
        px, py = P[:, 0], P[:, 1]
        dx = px[None, :] - px[:, None]
        dy = py[None, :] - py[:, None]
        dist = np.sqrt(dx * dx + dy * dy)
        safe = np.maximum(dist, 1e-9)
        edge = dist - (R[:, None] + R[None, :])

        # --- targeting: nearest enemy, edge to edge (blue rows look at red columns and vice versa)
        tl = np.concatenate([edge[:nb, nb:].argmin(axis=1) + nb, edge[nb:, :nb].argmin(axis=1)])
        tdist = edge[ar, tl]
        tg = idx[tl]
        self.target[idx] = tg
        inv = 1.0 / safe[ar, tl]
        dir_t = np.column_stack([dx[ar, tl] * inv, dy[ar, tl] * inv])
        self.facing[idx] = np.arctan2(dir_t[:, 1], dir_t[:, 0])

        rng_ = self.range[idx]
        ut = self.utype[idx]
        cix, ciy = self.terrain.cells(P, inside=True)
        ground = self.terrain.grid[cix, ciy]
        spd = self.speed[idx] * SPEED_MULT[ground, ut] * dt
        in_range = tdist <= rng_

        # --- movement
        hold = self.order[idx] == HOLD
        anchor = self.anchor[idx]
        to_t_from_anchor = self.cpos[tg] - anchor
        anchor_edge = np.sqrt((to_t_from_anchor**2).sum(1)) - R - self.radius[tg]
        engage = ~hold | (anchor_edge <= rng_ + c.hold_leash)

        step_len = np.where(in_range, 0.0, np.minimum(spd, tdist - 0.8 * rng_))
        move = dir_t * np.where(engage, step_len, 0.0)[:, None]

        # Around obstacles: if the straight line to the target is blocked,
        # follow the team's flow field towards the nearest reachable enemy.
        if self._obstacles:
            walking = engage & ~in_range
            if walking.any():
                wi = np.flatnonzero(walking)
                if self.tick % self.SIGHT_EVERY == 0:
                    self.detour[idx[wi]] = self.terrain.line_blocked(P[wi], self.cpos[tg[wi]])
                detour = wi[self.detour[idx[wi]]]
                for team in (BLUE, RED):
                    k = detour[T[detour] == team]
                    if len(k):
                        flow = self._flow_field(team)[cix[k], ciy[k]]
                        # No way round (e.g. no bridge): keep walking straight up
                        # to the obstacle; ranged units may then be in range.
                        way = (flow != 0).any(axis=1)
                        move[k[way]] = flow[way] * spd[k[way]][:, None]

        # HOLD units with nothing to fight walk back to their post.
        home = hold & ~engage
        if home.any():
            to_a = anchor[home] - P[home]
            la = np.sqrt((to_a**2).sum(1))
            move[home] = to_a / np.maximum(la, 1e-9)[:, None] * np.minimum(spd[home], la)[:, None]

        # --- separation: overlapping bodies push apart, heavier ones push harder
        edge[ar, ar] = np.inf  # a unit doesn't overlap itself
        pi, pj = np.nonzero(edge < 0.0)
        push = np.zeros((m, 2))
        if len(pi):
            # Add each unit's pushes own team first, then enemies, so both teams
            # add the same numbers in the same order (exact mirror symmetry).
            enemy_pair = T[pi] != T[pj]
            if enemy_pair.any() and not enemy_pair.all():
                order = np.argsort(enemy_pair, kind="stable")
                pi, pj = pi[order], pj[order]
            M = self.mass[idx]
            w = -edge[pi, pj] * M[pj] / (M[pi] + M[pj])
            u = np.column_stack([dx[pi, pj], dy[pi, pj]]) / safe[pi, pj][:, None]
            # Units on exactly the same spot have no direction to separate along.
            # Teammates split vertically (lower index downwards); enemies each
            # step back towards their own side. Both rules survive mirroring.
            same = dist[pi, pj] < 1e-9
            if same.any():
                enemy = T[pi] != T[pj]
                u[same] = 0.0
                u[same & enemy, 0] = np.where(T[pi] == BLUE, 1.0, -1.0)[same & enemy]
                u[same & ~enemy, 1] = np.sign(pj - pi)[same & ~enemy]
            np.add.at(push, pi, -w[:, None] * u * c.separation)

        newP = P + move + push
        if hold.any():
            off = newP[hold] - anchor[hold]
            lo = np.sqrt((off**2).sum(1))
            too_far = lo > c.hold_leash
            if too_far.any():
                hp_idx = np.flatnonzero(hold)[too_far]
                newP[hp_idx] = anchor[hold][too_far] + off[too_far] / lo[too_far, None] * c.hold_leash
        alive_lo, alive_hi = self._clamp_lo[idx], self._clamp_hi[idx]
        np.minimum(np.maximum(newP, alive_lo), alive_hi, out=newP)  # stay in the arena
        if self._obstacles:
            # Don't walk into rivers or rocks: slide along them if possible.
            bad = self.terrain.blocked(newP, inside=True) & ~IMPASSABLE[ground]
            if bad.any():
                b = np.flatnonzero(bad)
                for keep_x, keep_y in ((False, True), (True, False), (True, True)):
                    cand = np.column_stack([(P if keep_x else newP)[b, 0], (P if keep_y else newP)[b, 1]])
                    ok = ~self.terrain.blocked(cand, inside=True)
                    newP[b[ok]] = cand[ok]
                    b = b[~ok]
                    if not len(b):
                        break
        self.cpos[idx] = newP
        moved = float(np.abs(self.cpos[idx] - P).max()) if m else 0.0

        # --- attacks
        cd = self.cooldown[idx] - dt
        ready = in_range & (cd <= 0.0)
        dmg = DAMAGE[ut] * BONUS[ut, self.utype[tg]] * DEALT_MULT[ground, ut]
        rng_mask = self.ranged[idx]
        melee = ready & ~rng_mask
        np.add.at(incoming, tg[melee], dmg[melee])
        np.add.at(self.damage_dealt, T[melee], dmg[melee])
        shoot = ready & rng_mask
        if shoot.any():
            self.p_pos = np.concatenate([self.p_pos, P[shoot]])
            self.p_target = np.concatenate([self.p_target, tg[shoot]])
            self.p_damage = np.concatenate([self.p_damage, dmg[shoot]])
            self.p_speed = np.concatenate([self.p_speed, PROJ_SPEED[ut[shoot]]])
            self.p_team = np.concatenate([self.p_team, T[shoot]])
        cd[ready] = INTERVAL[ut[ready]]
        self.cooldown[idx] = np.maximum(cd, 0.0)

        # --- projectiles (fly towards the target's current position)
        if len(self.p_target):
            vec = self.cpos[self.p_target] - self.p_pos
            pd = np.sqrt((vec**2).sum(1))
            stride = self.p_speed * dt
            live = self.alive[self.p_target]
            hit = live & (pd <= stride + self.radius[self.p_target])
            landed = self.p_damage[hit] * RANGED_TAKEN_MULT[self.terrain.grid[self.terrain.cells(self.cpos[self.p_target[hit]], inside=True)]]
            np.add.at(incoming, self.p_target[hit], landed)
            np.add.at(self.damage_dealt, self.p_team[hit], landed)
            keep = live & ~hit
            self.p_pos = (self.p_pos + vec / np.maximum(pd, 1e-9)[:, None] * stride[:, None])[keep]
            self.p_target = self.p_target[keep]
            self.p_damage = self.p_damage[keep]
            self.p_speed = self.p_speed[keep]
            self.p_team = self.p_team[keep]

        # --- resolve damage simultaneously
        self.hp -= incoming
        if incoming.any():
            self.alive &= self.hp > 0.0
            self._alive_n = [int(self.alive[: self.n_blue].sum()), int(self.alive[self.n_blue:].sum())]
        self.tick += 1

        # --- stalemate breaker: e.g. both armies on HOLD, out of each other's reach
        quiet = moved < 1e-3 and not incoming.any() and not len(self.p_target)
        self.stall_ticks = self.stall_ticks + 1 if quiet else 0
        if c.stall_seconds > 0 and self.stall_ticks * dt >= c.stall_seconds:
            holding = self.alive & (self.order == HOLD)
            if holding.any():
                self.order[holding] = MARCH
                self.stall_broken = True
            else:
                self.deadlock = True  # e.g. the armies can't reach each other: a draw
            self.stall_ticks = 0

    def _flow_field(self, team: int) -> np.ndarray:
        """Per cell, the way towards the nearest enemy of `team`; refreshed every FLOW_EVERY ticks."""
        cached = self._flow.get(team)
        if cached is None or self.tick - cached[0] >= self.FLOW_EVERY:
            enemies = self.alive & (self.team != team)
            ix, iy = self.terrain.cells(self.cpos[enemies])
            sources = np.zeros(self.terrain.grid.shape, dtype=bool)
            sources[ix, iy] = True
            cached = (self.tick, self.terrain.flow_directions(self.terrain.distance_field(sources)))
            self._flow[team] = cached
        return cached[1]

    def _clamp_to_arena(self) -> None:
        np.minimum(np.maximum(self.cpos, self._clamp_lo), self._clamp_hi, out=self.cpos)
