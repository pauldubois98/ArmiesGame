"""Unit roster: stats as data, plus the counter (bonus damage) matrix.

Distances are in arena units, times in seconds. ``range`` is measured
edge-to-edge (centre distance minus both radii), so melee units with
range ~0.3 must be practically touching their target.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class UnitType:
    name: str
    hp: float
    damage: float
    attack_interval: float
    range: float
    speed: float
    cost: int
    radius: float
    ranged: bool = False
    projectile_speed: float = 0.0


UNIT_TYPES: tuple[UnitType, ...] = (
    UnitType("militia", hp=12, damage=3, attack_interval=0.8, range=0.3, speed=1.6, cost=1, radius=0.40),
    UnitType("pikeman", hp=30, damage=5, attack_interval=1.0, range=1.0, speed=1.2, cost=3, radius=0.50),
    UnitType("slinger", hp=10, damage=6, attack_interval=2.2, range=14.0, speed=1.4, cost=3, radius=0.40,
             ranged=True, projectile_speed=14.0),
    UnitType("rider", hp=36, damage=10, attack_interval=1.2, range=0.4, speed=3.0, cost=5, radius=0.60),
)

TYPE_INDEX: dict[str, int] = {u.name: i for i, u in enumerate(UNIT_TYPES)}
MILITIA, PIKEMAN, SLINGER, RIDER = range(4)
NUM_TYPES = len(UNIT_TYPES)

# BONUS[attacker, target] multiplies damage. Triangle:
# pikeman > rider > slinger > pikeman. Militia has no counters.
BONUS = np.ones((NUM_TYPES, NUM_TYPES))
BONUS[PIKEMAN, RIDER] = 1.5
BONUS[RIDER, SLINGER] = 1.5
BONUS[SLINGER, PIKEMAN] = 1.5

# Column arrays for vectorised lookup by type index.
HP = np.array([u.hp for u in UNIT_TYPES], dtype=np.float64)
DAMAGE = np.array([u.damage for u in UNIT_TYPES], dtype=np.float64)
INTERVAL = np.array([u.attack_interval for u in UNIT_TYPES], dtype=np.float64)
RANGE = np.array([u.range for u in UNIT_TYPES], dtype=np.float64)
SPEED = np.array([u.speed for u in UNIT_TYPES], dtype=np.float64)
COST = np.array([u.cost for u in UNIT_TYPES], dtype=np.int64)
RADIUS = np.array([u.radius for u in UNIT_TYPES], dtype=np.float64)
RANGED = np.array([u.ranged for u in UNIT_TYPES], dtype=bool)
PROJ_SPEED = np.array([u.projectile_speed for u in UNIT_TYPES], dtype=np.float64)
MASS = RADIUS**2


def type_id(t: int | str) -> int:
    return TYPE_INDEX[t] if isinstance(t, str) else int(t)
