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


def _shield_wall(c: BattleConfig, block=block) -> Deployment:
    mid = c.height / 2
    return (
        block(PIKEMAN, 12, 15, mid, cols=2, order=HOLD)
        + block(SLINGER, 6, 10, mid, cols=1, order=HOLD)
    )


def _cavalry_charge(c: BattleConfig, block=block) -> Deployment:
    mid = c.height / 2
    return block(RIDER, 6, 14, mid - 8, cols=2) + block(RIDER, 6, 14, mid + 8, cols=2)


def _skirmishers(c: BattleConfig, block=block) -> Deployment:
    mid = c.height / 2
    return (
        block(MILITIA, 15, 15, mid, cols=1)
        + block(SLINGER, 15, 9, mid, cols=1, order=HOLD)
    )


def _horde(c: BattleConfig, block=block) -> Deployment:
    return block(MILITIA, 60, 12, c.height / 2, cols=4)


def _balanced(c: BattleConfig, block=block) -> Deployment:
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


def cell_block(utype: int, count: int, x: float, y: float, cols: int, order: int = MARCH,
               spacing: float | None = None, hold_time: float = np.inf) -> Deployment:
    """``block`` with one cell between units, shifted so they sit on cell centres."""
    dep = block(utype, count, x, y, cols, order, spacing=1.0, hold_time=hold_time)
    if len(dep):
        x0, y0 = dep.xy[0]
        dep.xy += [np.floor(x0) + 0.5 - x0, np.floor(y0) + 0.5 - y0]
    return dep


def preset(name: str, team: int = BLUE, config: BattleConfig | None = None, cells: bool = False) -> Deployment:
    """A preset army. ``cells=True`` lays every block out on cell centres
    (x + 0.5, y + 0.5), one unit per cell, as the competition format and the
    website need; the default keeps the original, slightly tighter spacing."""
    c = config or BattleConfig()
    dep = PRESETS[name](c, cell_block if cells else block)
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
