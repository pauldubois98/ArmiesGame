"""Terrain: a grid of 1×1 cells over the arena, and its effect on units.

Cell types
    plain   no effect
    forest  slows units (riders most), gives cover from projectiles, and
            blunts pikeman and rider attacks made from inside it
    river   impassable; projectiles fly over it
    bridge  plain ground over a river: the way across
    rocks   impassable; projectiles fly over them

Units walk straight at their target. When the straight line crosses an
impassable cell, they follow a distance map ("flow field") to the nearest
enemy around the obstacle instead.

Everything here keeps the battle exactly mirror-symmetric when the map is.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .units import MILITIA, NUM_TYPES, PIKEMAN, RIDER, SLINGER

PLAIN, FOREST, RIVER, BRIDGE, ROCKS = range(5)
TERRAIN_NAMES = ["plain", "forest", "river", "bridge", "rocks"]
NUM_TERRAINS = len(TERRAIN_NAMES)

IMPASSABLE = np.array([False, False, True, False, True])

# Movement speed multiplier: SPEED_MULT[terrain, unit type].
SPEED_MULT = np.ones((NUM_TERRAINS, NUM_TYPES))
SPEED_MULT[FOREST, MILITIA] = 0.8
SPEED_MULT[FOREST, PIKEMAN] = 0.6  # long pikes snag on branches
SPEED_MULT[FOREST, SLINGER] = 0.8
SPEED_MULT[FOREST, RIDER] = 0.45
SPEED_MULT[IMPASSABLE] = 0.0

# Damage multiplier for attacks made by a unit standing on the terrain: DEALT_MULT[terrain, unit type].
DEALT_MULT = np.ones((NUM_TERRAINS, NUM_TYPES))
DEALT_MULT[FOREST, PIKEMAN] = 0.7  # no room for a pike line
DEALT_MULT[FOREST, RIDER] = 0.6  # no room to charge

# Damage multiplier for projectiles hitting a unit standing on the terrain.
RANGED_TAKEN_MULT = np.ones(NUM_TERRAINS)
RANGED_TAKEN_MULT[FOREST] = 0.5  # cover

# Flow-field step costs. Halves keep every distance an exact binary fraction.
_PATH_COST = np.array([2.0, 3.0, np.inf, 2.0, np.inf])  # per orthogonal step into the cell
_DIAG = 1.5  # a diagonal step costs 1.5× an orthogonal one
_NEIGHBOURS = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]


@dataclass
class Terrain:
    """grid[ix, iy] is the terrain of the cell [ix, ix+1) × [iy, iy+1)."""

    grid: np.ndarray

    @classmethod
    def plain(cls, width: int, height: int) -> "Terrain":
        return cls(np.zeros((int(width), int(height)), dtype=np.int8))

    @property
    def width(self) -> int:
        return self.grid.shape[0]

    @property
    def height(self) -> int:
        return self.grid.shape[1]

    @property
    def is_plain(self) -> bool:
        return not self.grid.any()

    @property
    def has_obstacles(self) -> bool:
        return bool(IMPASSABLE[self.grid].any())

    def mirrored(self) -> "Terrain":
        return Terrain(self.grid[::-1].copy())

    def is_symmetric(self) -> bool:
        return bool(np.array_equal(self.grid, self.grid[::-1]))

    # Text form: one string per row (y), one digit per cell, top row first.
    def to_rows(self) -> list[str]:
        return ["".join(str(int(v)) for v in self.grid[:, iy]) for iy in range(self.height)]

    @classmethod
    def from_rows(cls, rows: list[str]) -> "Terrain":
        h, w = len(rows), len(rows[0]) if rows else 0
        if any(len(r) != w for r in rows):
            raise ValueError("terrain rows must all have the same length")
        grid = np.array([[int(ch) for ch in r] for r in rows], dtype=np.int8).T.copy() if h else np.zeros((0, 0), np.int8)
        if grid.size and (grid.min() < 0 or grid.max() >= NUM_TERRAINS):
            raise ValueError("unknown terrain type")
        return cls(grid)

    # ------------------------------------------------------------ cell lookup

    def cells(self, cpos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Cell indices of centre-relative positions (x measured from the arena centre).

        x is floored symmetrically, so a position and its mirror image always
        land in mirrored cells (the cell boundary belongs to the outer cell).
        """
        half = self.width // 2
        x = cpos[..., 0]
        ax = np.floor(np.abs(x)).astype(np.int64)
        ix = np.where(np.signbit(x), half - 1 - ax, half + ax)
        ix = np.minimum(np.maximum(ix, 0), self.width - 1)
        iy = np.minimum(np.maximum(cpos[..., 1].astype(np.int64), 0), self.height - 1)  # y >= 0: truncation = floor
        return ix, iy

    def at(self, cpos: np.ndarray) -> np.ndarray:
        ix, iy = self.cells(cpos)
        return self.grid[ix, iy]

    def blocked(self, cpos: np.ndarray) -> np.ndarray:
        if not hasattr(self, "_impassable") or self._impassable.shape != self.grid.shape:
            self._impassable = IMPASSABLE[self.grid]
        ix, iy = self.cells(cpos)
        return self._impassable[ix, iy]

    def line_blocked(self, a: np.ndarray, b: np.ndarray, step: float = 0.4) -> np.ndarray:
        """For each pair of rows a[i] → b[i], does the segment cross an impassable cell?"""
        if not len(a):
            return np.zeros(0, dtype=bool)
        length = np.sqrt(((b - a) ** 2).sum(1))
        k = int(np.ceil(length.max() / step)) + 1
        t = np.linspace(0.0, 1.0, k + 1)[None, :, None]
        pts = a[:, None, :] + (b - a)[:, None, :] * t
        return self.blocked(pts).any(axis=1)

    # ------------------------------------------------------------- flow field

    def distance_field(self, sources: np.ndarray) -> np.ndarray:
        """Walking cost from every cell to the nearest source cell (bool grid)."""
        w, h = self.grid.shape
        cost = np.full((w + 2, h + 2), np.inf)
        cost[1:-1, 1:-1] = _PATH_COST[self.grid]
        D = np.full((w + 2, h + 2), np.inf)
        inner = D[1:-1, 1:-1]
        inner[sources & np.isfinite(cost[1:-1, 1:-1])] = 0.0
        step = [(dx, dy, cost[1:-1, 1:-1] * (_DIAG if dx and dy else 1.0)) for dx, dy in _NEIGHBOURS]
        nbs = [(D[1 + dx:w + 1 + dx, 1 + dy:h + 1 + dy], c) for dx, dy, c in step]
        tmp = np.empty_like(inner)
        while True:
            before = inner.copy()
            for _ in range(4):  # check for convergence every few sweeps
                for nb, c in nbs:
                    # moving from this cell to that neighbour and on to a source
                    np.add(nb, c, out=tmp)
                    np.minimum(inner, tmp, out=inner)
            if np.array_equal(before, inner):
                return inner

    def descent(self, D: np.ndarray, cpos: np.ndarray) -> np.ndarray:
        """Unit direction downhill on distance field D from each position (zero if stuck).

        Each neighbour pulls in proportion to how much closer it is. Left and
        right pulls are summed separately and in the same order so the result
        is exactly mirror-symmetric.
        """
        w, h = D.shape
        ix, iy = self.cells(cpos)
        Dp = np.full((w + 2, h + 2), np.inf)
        Dp[1:-1, 1:-1] = D
        here = D[ix, iy]
        ok = np.isfinite(here)

        def gain(dx, dy):
            nb = Dp[ix + 1 + dx, iy + 1 + dy]
            fine = ok & np.isfinite(nb)
            g = np.where(fine, here - np.where(fine, nb, 0.0), 0.0)
            g = np.maximum(g, 0.0)
            return g * (np.sqrt(0.5) if dx and dy else 1.0)

        g = {(dx, dy): gain(dx, dy) for dx, dy in _NEIGHBOURS}
        right = (g[1, -1] + g[1, 1]) + g[1, 0]
        left = (g[-1, -1] + g[-1, 1]) + g[-1, 0]
        down = (g[-1, 1] + g[1, 1]) + g[0, 1]
        up = (g[-1, -1] + g[1, -1]) + g[0, -1]
        v = np.stack([right - left, down - up], axis=-1)
        n = np.sqrt((v**2).sum(-1))
        return np.where(n[:, None] > 0, v / np.maximum(n, 1e-12)[:, None], 0.0)


# ---------------------------------------------------------------- presets


def _river(t: Terrain, bridges: list[tuple[int, int]]) -> None:
    mid = t.width // 2
    t.grid[mid - 1:mid + 1, :] = RIVER
    for y0, y1 in bridges:
        t.grid[mid - 1:mid + 1, y0:y1] = BRIDGE


def map_preset(name: str, width: int = 60, height: int = 40) -> Terrain:
    """Left/right symmetric maps, so neither side has the better ground."""
    t = Terrain.plain(width, height)
    g = t.grid
    if name == "open field":
        pass
    elif name == "river crossing":
        _river(t, [(8, 11), (29, 32)])
    elif name == "twin woods":
        g[22:27, 4:14] = FOREST
        g[22:27, 26:36] = FOREST
        g[33:38, 4:14] = FOREST
        g[33:38, 26:36] = FOREST
    elif name == "rocky pass":
        g[27:33, 0:15] = ROCKS
        g[27:33, 25:40] = ROCKS
        g[24:27, 13:17] = FOREST
        g[33:36, 13:17] = FOREST
        g[24:27, 23:27] = FOREST
        g[33:36, 23:27] = FOREST
    elif name == "forest river":
        _river(t, [(18, 22)])
        g[20:28, 0:12] = FOREST
        g[32:40, 0:12] = FOREST
        g[20:28, 28:40] = FOREST
        g[32:40, 28:40] = FOREST
    else:
        raise KeyError(f"unknown map {name!r}")
    assert t.is_symmetric()
    return t


MAP_PRESETS = ["open field", "river crossing", "twin woods", "rocky pass", "forest river"]
