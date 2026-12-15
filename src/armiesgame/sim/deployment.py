"""Army deployment: which units stand where, with which order.

A deployment is independent of team; the battle decides which side it
belongs to. Coordinates are absolute arena coordinates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

from .config import BLUE, HOLD, MARCH, BattleConfig
from .units import COST, NUM_TYPES, UNIT_TYPES, type_id

ORDER_NAMES = ("march", "hold")


def order_id(o: int | str) -> int:
    if isinstance(o, str):
        return ORDER_NAMES.index(o.lower())
    return int(o)


@dataclass
class Deployment:
    types: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    xy: np.ndarray = field(default_factory=lambda: np.zeros((0, 2), dtype=np.float64))
    orders: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))

    def __post_init__(self) -> None:
        self.types = np.asarray(self.types, dtype=np.int64).reshape(-1)
        self.xy = np.asarray(self.xy, dtype=np.float64).reshape(-1, 2)
        self.orders = np.asarray(self.orders, dtype=np.int64).reshape(-1)
        if not (len(self.types) == len(self.xy) == len(self.orders)):
            raise ValueError("types, xy and orders must have the same length")
        if len(self.types) and (self.types.min() < 0 or self.types.max() >= NUM_TYPES):
            raise ValueError("unknown unit type")
        if len(self.orders) and not np.isin(self.orders, (MARCH, HOLD)).all():
            raise ValueError("unknown order")

    def __len__(self) -> int:
        return len(self.types)

    @classmethod
    def from_units(cls, units: Iterable) -> Deployment:
        """From (type, x, y[, order]) tuples or {"type","x","y","order"} dicts."""
        types, xy, orders = [], [], []
        for u in units:
            if isinstance(u, dict):
                t, x, y, o = u["type"], u["x"], u["y"], u.get("order", MARCH)
            else:
                t, x, y, *rest = u
                o = rest[0] if rest else MARCH
            types.append(type_id(t))
            xy.append((float(x), float(y)))
            orders.append(order_id(o))
        return cls(np.array(types, dtype=np.int64), np.array(xy).reshape(-1, 2), np.array(orders, dtype=np.int64))

    def to_units(self) -> list[dict]:
        return [
            {"type": UNIT_TYPES[t].name, "x": float(x), "y": float(y), "order": ORDER_NAMES[o]}
            for t, (x, y), o in zip(self.types, self.xy, self.orders)
        ]

    def cost(self) -> int:
        return int(COST[self.types].sum())

    def counts(self) -> np.ndarray:
        return np.bincount(self.types, minlength=NUM_TYPES)

    def mirrored(self, width: float) -> Deployment:
        """Reflect left<->right, e.g. to turn a blue formation into a red one."""
        xy = self.xy.copy()
        xy[:, 0] = width - xy[:, 0]
        return Deployment(self.types.copy(), xy, self.orders.copy())

    def __add__(self, other: Deployment) -> Deployment:
        return Deployment(
            np.concatenate([self.types, other.types]),
            np.concatenate([self.xy, other.xy]),
            np.concatenate([self.orders, other.orders]),
        )


def zone(team: int, config: BattleConfig) -> tuple[float, float, float, float]:
    """Deployment rectangle (x0, y0, x1, y1) for a team."""
    if team == BLUE:
        return (0.0, 0.0, config.deploy_depth, config.height)
    return (config.width - config.deploy_depth, 0.0, config.width, config.height)


def validate(dep: Deployment, team: int, config: BattleConfig, budget: int | None = None) -> list[str]:
    """Return a list of problems (empty if the deployment is legal)."""
    errors = []
    x0, y0, x1, y1 = zone(team, config)
    x, y = dep.xy[:, 0], dep.xy[:, 1]
    outside = ~((x >= x0) & (x <= x1) & (y >= y0) & (y <= y1))
    if outside.any():
        errors.append(f"{int(outside.sum())} unit(s) outside the deployment zone")
    if budget is not None and dep.cost() > budget:
        errors.append(f"cost {dep.cost()} exceeds budget {budget}")
    if config.max_units_per_side and len(dep) > config.max_units_per_side:
        errors.append(f"{len(dep)} units exceeds limit {config.max_units_per_side}")
    return errors
