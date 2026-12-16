"""Helpers to build formations, plus a few preset armies.

Presets are built on the blue (left) side; use ``Deployment.mirrored``
or ``preset(name, team=RED)`` to put them on the right.
"""

from __future__ import annotations

from typing import Callable

import numpy as np

from .config import BLUE, HOLD, MARCH, BattleConfig
from .deployment import Deployment
from .units import COST, MILITIA, PIKEMAN, RADIUS, RIDER, SLINGER


def block(utype: int, count: int, x: float, y: float, cols: int, order: int = MARCH,
          spacing: float | None = None, hold_time: float = np.inf) -> Deployment:
    """A rectangular block centred on (x, y). ``cols`` units deep (along x).

    ``hold_time``: seconds a HOLD block holds before marching (inf = forever)."""
    if count <= 0:
        return Deployment()
    s = spacing if spacing is not None else 2 * RADIUS[utype] + 0.25
    rows = int(np.ceil(count / cols))
    k = np.arange(count)
    cx = (k % cols - (cols - 1) / 2) * s
    cy = (k // cols - (rows - 1) / 2) * s
    xy = np.column_stack([x - cx, y + cy])  # first column faces the enemy (larger x)
    return Deployment(np.full(count, utype), xy, np.full(count, order), np.full(count, float(hold_time)))


def _shield_wall(c: BattleConfig) -> Deployment:
    mid = c.height / 2
    return (
        block(PIKEMAN, 12, 15, mid, cols=2, order=HOLD)
        + block(SLINGER, 6, 10, mid, cols=1, order=HOLD)
    )


def _cavalry_charge(c: BattleConfig) -> Deployment:
    mid = c.height / 2
    return block(RIDER, 6, 14, mid - 8, cols=2) + block(RIDER, 6, 14, mid + 8, cols=2)


def _skirmishers(c: BattleConfig) -> Deployment:
    mid = c.height / 2
    return (
        block(MILITIA, 15, 15, mid, cols=1)
        + block(SLINGER, 15, 9, mid, cols=1, order=HOLD)
    )


def _horde(c: BattleConfig) -> Deployment:
    return block(MILITIA, 60, 12, c.height / 2, cols=4)


def _balanced(c: BattleConfig) -> Deployment:
    mid = c.height / 2
    return (
        block(PIKEMAN, 6, 15, mid, cols=1)
        + block(MILITIA, 9, 15, mid - 8, cols=1)
        + block(SLINGER, 5, 9, mid, cols=1, order=HOLD)
        + block(RIDER, 3, 13, mid + 10, cols=1)
    )


PRESETS: dict[str, Callable[[BattleConfig], Deployment]] = {
    "shield wall": _shield_wall,
    "cavalry charge": _cavalry_charge,
    "skirmishers": _skirmishers,
    "horde": _horde,
    "balanced": _balanced,
}


def preset(name: str, team: int = BLUE, config: BattleConfig | None = None) -> Deployment:
    c = config or BattleConfig()
    dep = PRESETS[name](c)
    return dep if team == BLUE else dep.mirrored(c.width)


def random_deployment(rng: np.random.Generator, budget: int, team: int = BLUE,
                      config: BattleConfig | None = None, hold_prob: float = 0.3) -> Deployment:
    """Spend ``budget`` on random units in a few random blocks. Used by tools and as an AI baseline."""
    c = config or BattleConfig()
    parts = []
    left = budget
    while left >= COST.min():
        affordable = np.flatnonzero(COST <= left)
        t = int(rng.choice(affordable))
        n = int(rng.integers(1, max(2, left // COST[t]) + 1))
        n = min(n, left // int(COST[t]))
        left -= n * int(COST[t])
        cols = int(rng.integers(1, 4))
        x = rng.uniform(3, c.deploy_depth - 3)
        y = rng.uniform(4, c.height - 4)
        order = HOLD if rng.random() < hold_prob else MARCH
        parts.append(block(t, n, x, y, cols=cols, order=order))
    dep = sum(parts[1:], parts[0]) if parts else Deployment()
    dep.xy[:, 0] = np.clip(dep.xy[:, 0], 0.5, c.deploy_depth - 0.5)
    dep.xy[:, 1] = np.clip(dep.xy[:, 1], 0.5, c.height - 0.5)
    return dep if team == BLUE else dep.mirrored(c.width)
