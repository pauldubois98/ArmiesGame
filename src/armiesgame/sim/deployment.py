"""Army deployment: which units stand where, with which order.

A deployment is independent of team; the battle decides which side it
belongs to. Coordinates are absolute arena coordinates.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

from .config import BLUE, HOLD, MARCH, BattleConfig
from .units import COST, NUM_TYPES, UNIT_TYPES, type_id

ORDER_NAMES = ("march", "hold")

# Army strings (the competition CSV format, docs/COMPETITION.md §3): one
# "T:x:y:O" per unit, units separated by ";". T is a unit letter; x, y are
# the integer indices of the unit's 1×1 cell (the unit stands at the cell
# centre, x + 0.5, y + 0.5); O is one of the four orders: M march,
# H10 / H30 hold 10 / 30 s then march, H hold forever.
TYPE_LETTERS = "MPSR"  # militia, pikeman, slinger, rider (UNIT_TYPES order)
ORDER_CODES = {"M": (MARCH, np.inf), "H10": (HOLD, 10.0), "H30": (HOLD, 30.0), "H": (HOLD, np.inf)}
_CELL = re.compile(r"\d+")


def order_id(o: int | str) -> int:
    if isinstance(o, str):
        return ORDER_NAMES.index(o.lower())
    return int(o)


@dataclass
class Deployment:
    types: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    xy: np.ndarray = field(default_factory=lambda: np.zeros((0, 2), dtype=np.float64))
    orders: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    # Seconds a HOLD unit holds before it starts to MARCH; inf = hold for the whole battle.
    # Ignored for MARCH units. None means inf for every unit.
    hold_times: np.ndarray | None = None

    def __post_init__(self) -> None:
        self.types = np.asarray(self.types, dtype=np.int64).reshape(-1)
        self.xy = np.asarray(self.xy, dtype=np.float64).reshape(-1, 2)
        self.orders = np.asarray(self.orders, dtype=np.int64).reshape(-1)
        if self.hold_times is None:
            self.hold_times = np.full(len(self.types), np.inf)
        self.hold_times = np.asarray(self.hold_times, dtype=np.float64).reshape(-1)
        if not (len(self.types) == len(self.xy) == len(self.orders) == len(self.hold_times)):
            raise ValueError("types, xy, orders and hold_times must have the same length")
        if len(self.types) and (self.types.min() < 0 or self.types.max() >= NUM_TYPES):
            raise ValueError("unknown unit type")
        if len(self.orders) and not np.isin(self.orders, (MARCH, HOLD)).all():
            raise ValueError("unknown order")
        if len(self.hold_times) and (np.isnan(self.hold_times).any() or (self.hold_times < 0).any()):
            raise ValueError("hold_times must be >= 0 (inf = forever)")

    def __len__(self) -> int:
        return len(self.types)

    @classmethod
    def from_units(cls, units: Iterable) -> Deployment:
        """From (type, x, y[, order[, hold_time]]) tuples or {"type","x","y","order","hold_time"} dicts.

        A missing or null hold_time means hold forever."""
        types, xy, orders, holds = [], [], [], []
        for u in units:
            if isinstance(u, dict):
                t, x, y = u["type"], u["x"], u["y"]
                o, h = u.get("order", MARCH), u.get("hold_time")
            else:
                t, x, y, *rest = u
                o = rest[0] if rest else MARCH
                h = rest[1] if len(rest) > 1 else None
            types.append(type_id(t))
            xy.append((float(x), float(y)))
            orders.append(order_id(o))
            holds.append(np.inf if h is None else float(h))
        return cls(np.array(types, dtype=np.int64), np.array(xy).reshape(-1, 2),
                   np.array(orders, dtype=np.int64), np.array(holds, dtype=np.float64))

    @classmethod
    def from_string(cls, text: str) -> Deployment:
        """Parse an army string such as "P:44:20:M;S:47:18:H30".

        x, y are cell indices; each unit is placed at its cell centre. An
        empty string is an empty army. Raises ValueError on anything
        malformed: an unknown type or order, a cell that isn't a non-negative
        integer, or an empty unit between separators. Whether the cells are
        inside the arena and the right zone is for `validate` to say.
        """
        text = text.strip()
        if not text:
            return cls()
        types, xy, orders, holds = [], [], [], []
        for k, unit in enumerate(text.split(";")):
            parts = unit.strip().split(":")
            if len(parts) != 4:
                raise ValueError(f"unit {k}: expected T:x:y:O, got {unit!r}")
            t, x, y, o = (p.strip() for p in parts)
            if len(t) != 1 or t not in TYPE_LETTERS:
                raise ValueError(f"unit {k}: unknown type {t!r} (use one of {', '.join(TYPE_LETTERS)})")
            if o not in ORDER_CODES:
                raise ValueError(f"unit {k}: unknown order {o!r} (use one of {', '.join(ORDER_CODES)})")
            for v in (x, y):
                if not _CELL.fullmatch(v):
                    raise ValueError(f"unit {k}: cell {v!r} is not a non-negative integer")
            types.append(TYPE_LETTERS.index(t))
            xy.append((int(x) + 0.5, int(y) + 0.5))
            order, hold = ORDER_CODES[o]
            orders.append(order)
            holds.append(hold)
        return cls(np.array(types, dtype=np.int64), np.array(xy, dtype=np.float64).reshape(-1, 2),
                   np.array(orders, dtype=np.int64), np.array(holds, dtype=np.float64))

    def to_string(self) -> str:
        """The army string for this deployment.

        Raises ValueError if a unit isn't at a cell centre, or a HOLD unit has
        a hold time other than 10 s, 30 s or forever: the format can't
        express either."""
        codes = {(order, hold): code for code, (order, hold) in ORDER_CODES.items()}
        out = []
        for t, (x, y), o, h in zip(self.types, self.xy, self.orders, self.hold_times):
            key = (MARCH, np.inf) if o == MARCH else (HOLD, float(h))
            if key not in codes:
                raise ValueError(f"hold time {h} s can't be written: only 10, 30 or forever")
            ix, iy = x - 0.5, y - 0.5
            if not (ix == int(ix) >= 0 and iy == int(iy) >= 0):
                raise ValueError(f"unit at ({x}, {y}) is not at a cell centre")
            out.append(f"{TYPE_LETTERS[t]}:{int(ix)}:{int(iy)}:{codes[key]}")
        return ";".join(out)

    def to_units(self) -> list[dict]:
        """JSON-friendly; hold_time is null for "forever" (JSON has no infinity)."""
        return [
            {"type": UNIT_TYPES[t].name, "x": float(x), "y": float(y), "order": ORDER_NAMES[o],
             "hold_time": None if np.isinf(h) else float(h)}
            for t, (x, y), o, h in zip(self.types, self.xy, self.orders, self.hold_times)
        ]

    def cost(self) -> int:
        return int(COST[self.types].sum())

    def counts(self) -> np.ndarray:
        return np.bincount(self.types, minlength=NUM_TYPES)

    def mirrored(self, width: float) -> Deployment:
        """Reflect left<->right, e.g. to turn a blue formation into a red one."""
        xy = self.xy.copy()
        xy[:, 0] = width - xy[:, 0]
        return Deployment(self.types.copy(), xy, self.orders.copy(), self.hold_times.copy())

    def __add__(self, other: Deployment) -> Deployment:
        return Deployment(
            np.concatenate([self.types, other.types]),
            np.concatenate([self.xy, other.xy]),
            np.concatenate([self.orders, other.orders]),
            np.concatenate([self.hold_times, other.hold_times]),
        )


def zone(team: int, config: BattleConfig) -> tuple[float, float, float, float]:
    """Deployment rectangle (x0, y0, x1, y1) for a team."""
    if team == BLUE:
        return (0.0, 0.0, config.deploy_depth, config.height)
    return (config.width - config.deploy_depth, 0.0, config.width, config.height)


def validate(dep: Deployment, team: int, config: BattleConfig, budget: int | None = None,
             terrain=None) -> list[str]:
    """Return a list of problems (empty if the deployment is legal)."""
    errors = []
    x0, y0, x1, y1 = zone(team, config)
    x, y = dep.xy[:, 0], dep.xy[:, 1]
    outside = ~((x >= x0) & (x <= x1) & (y >= y0) & (y <= y1))
    if outside.any():
        errors.append(f"{int(outside.sum())} unit(s) outside the deployment zone")
    if terrain is not None and len(dep):
        cpos = dep.xy - np.array([config.width / 2, 0.0])
        stuck = terrain.blocked(cpos)
        if stuck.any():
            errors.append(f"{int(stuck.sum())} unit(s) on impassable ground (river or rocks)")
    if budget is not None and dep.cost() > budget:
        errors.append(f"cost {dep.cost()} exceeds budget {budget}")
    if config.max_units_per_side and len(dep) > config.max_units_per_side:
        errors.append(f"{len(dep)} units exceeds limit {config.max_units_per_side}")
    return errors
