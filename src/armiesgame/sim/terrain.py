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
_BIG = float(2**20)  # stands in for an impassable cell inside the sweeps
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

    def cells(self, cpos: np.ndarray, inside: bool = False) -> tuple[np.ndarray, np.ndarray]:
        """Cell indices of centre-relative positions (x measured from the arena centre).

        x is floored symmetrically, so a position and its mirror image always
        land in mirrored cells (the cell boundary belongs to the outer cell).
        Pass inside=True when every position is known to be within the arena
        (bodies are clamped to it), which skips the clipping.
        """
        half = self.width // 2
        x = cpos[..., 0]
        ax = np.abs(x).astype(np.int64)  # truncation of |x| = floor
        ix = np.where(np.signbit(x), half - 1 - ax, half + ax)
        iy = cpos[..., 1].astype(np.int64)  # y >= 0: truncation = floor
        if not inside:  # positions might be outside the arena: clip to the edge cells
            ix = np.minimum(np.maximum(ix, 0), self.width - 1)
            iy = np.minimum(np.maximum(iy, 0), self.height - 1)
        return ix, iy

    def at(self, cpos: np.ndarray) -> np.ndarray:
        ix, iy = self.cells(cpos)
        return self.grid[ix, iy]

    def blocked(self, cpos: np.ndarray, inside: bool = False) -> np.ndarray:
        if not hasattr(self, "_impassable") or self._impassable.shape != self.grid.shape:
            self._impassable = IMPASSABLE[self.grid]
        ix, iy = self.cells(cpos, inside)
        return self._impassable[ix, iy]

    def line_blocked(self, a: np.ndarray, b: np.ndarray, step: float = 0.5) -> np.ndarray:
        """For each pair of rows a[i] → b[i], does the segment cross an impassable cell?"""
        if not len(a):
            return np.zeros(0, dtype=bool)
        length = np.sqrt(((b - a) ** 2).sum(1))
        k = int(np.ceil(length.max() / step)) + 1
        t = np.linspace(0.0, 1.0, k + 1)[None, :, None]
        pts = a[:, None, :] + (b - a)[:, None, :] * t
        return self.blocked(pts, inside=True).any(axis=1)  # segments between bodies stay in the arena

    # ------------------------------------------------------------- flow field

    def _lines(self):
        """Every row, column and diagonal of the grid as padded rows of flat cell indices.

        Rebuilt only when the grid changes. Padding points at a sentinel cell
        (index W*H) that is never reachable.
        """
        key = self.grid.tobytes()
        if getattr(self, "_lines_key", None) == key:
            return self._lines_cache
        w, h = self.grid.shape
        sentinel = w * h
        families = []
        for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1)):
            starts = [(ix, iy) for ix in range(w) for iy in range(h)
                      if not (0 <= ix - dx < w and 0 <= iy - dy < h)]
            lines = []
            for ix, iy in starts:
                line = []
                while 0 <= ix < w and 0 <= iy < h:
                    line.append(ix * h + iy)
                    ix += dx
                    iy += dy
                lines.append(line)
            n = max(len(line) for line in lines)
            L = np.full((len(lines), n), sentinel, dtype=np.int64)
            for k, line in enumerate(lines):
                L[k, :len(line)] = line
            cost = np.append(np.where(IMPASSABLE[self.grid], _BIG, _PATH_COST[self.grid]).ravel(), _BIG)
            C = cost[L] * (_DIAG if dx and dy else 1.0)
            families.append((L, np.cumsum(C, axis=1), np.cumsum(C[:, ::-1], axis=1)))
        self._lines_key, self._lines_cache = key, families
        return families

    def distance_field(self, sources: np.ndarray) -> np.ndarray:
        """Walking cost from every cell to the nearest source cell (bool grid).

        Each pass sweeps every row, column and diagonal in both directions:
        along a line, D[i] = min_j<=i (D[j] + cost of the cells after j up to i),
        which a prefix sum and a running minimum give in one go. Passes repeat
        until nothing changes, which takes a handful because a path only needs
        one pass per change of direction. All costs are exact binary
        fractions, so the result is exact (and mirror-symmetric).
        """
        w, h = self.grid.shape
        batch = sources.ndim == 3  # several fields at once: sources is (k, W, H)
        src = sources.reshape(-1, w * h) & ~IMPASSABLE[self.grid].ravel()
        D = np.full((len(src), w * h + 1), np.inf)
        D[:, :-1][src] = 0.0
        families = self._lines()
        while True:
            before = D.copy()
            for L, P, Pr in families:
                V = D[:, L]
                V = np.minimum(V, np.minimum.accumulate(V - P, axis=2) + P)
                Vr = V[:, :, ::-1]
                V = np.minimum(Vr, np.minimum.accumulate(Vr - Pr, axis=2) + Pr)[:, :, ::-1]
                V[V >= _BIG] = np.inf  # paths through rivers or rocks don't count
                D[:, L] = V
                D[:, -1] = np.inf
            if np.array_equal(before, D):
                out = D[:, :-1].reshape(-1, w, h)
                return out if batch else out[0]

    def flow_directions(self, D: np.ndarray) -> np.ndarray:
        """Unit direction downhill on distance field D for every cell, (..., W, H, 2); zero if stuck.

        Each neighbour pulls in proportion to how much closer it is. Left and
        right pulls are summed separately and in the same order so the result
        is exactly mirror-symmetric.
        """
        w, h = D.shape[-2:]
        Dp = np.full(D.shape[:-2] + (w + 2, h + 2), np.inf)
        Dp[..., 1:-1, 1:-1] = D
        ok = np.isfinite(D)

        def gain(dx, dy):
            nb = Dp[..., 1 + dx:w + 1 + dx, 1 + dy:h + 1 + dy]
            fine = ok & np.isfinite(nb)
            g = np.maximum(np.where(fine, D - np.where(fine, nb, 0.0), 0.0), 0.0)
            return g * (np.sqrt(0.5) if dx and dy else 1.0)

        g = {(dx, dy): gain(dx, dy) for dx, dy in _NEIGHBOURS}
        right = (g[1, -1] + g[1, 1]) + g[1, 0]
        left = (g[-1, -1] + g[-1, 1]) + g[-1, 0]
        down = (g[-1, 1] + g[1, 1]) + g[0, 1]
        up = (g[-1, -1] + g[1, -1]) + g[0, -1]
        v = np.stack([right - left, down - up], axis=-1)
        n = np.sqrt((v**2).sum(-1))[..., None]
        return np.where(n > 0, v / np.maximum(n, 1e-12), 0.0)


# ---------------------------------------------------------------- presets


def _river(t: Terrain, bridges: list[tuple[int, int]]) -> None:
    mid = t.width // 2
    t.grid[mid - 1:mid + 1, :] = RIVER
    for y0, y1 in bridges:
        t.grid[mid - 1:mid + 1, y0:y1] = BRIDGE


def _sym(g: np.ndarray, x0: int, x1: int, y0: int, y1: int, kind: int) -> None:
    """Paint cells [x0, x1) × [y0, y1) and their left/right mirror image."""
    w = g.shape[0]
    g[x0:x1, y0:y1] = kind
    g[w - x1:w - x0, y0:y1] = kind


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
    elif name == "deep forest":
        g[18:42, :] = FOREST  # a wood across the whole middle
        g[18:42, 9:12] = PLAIN  # two paths through it
        g[18:42, 28:31] = PLAIN
        g[25:35, 16:24] = PLAIN  # a clearing in the centre
        g[28:32, 19:21] = ROCKS  # with a rock outcrop
        for x0, x1 in ((8, 18), (42, 52)):  # wooded corners in both deployment zones
            g[x0:x1, 0:5] = FOREST
            g[x0:x1, 35:40] = FOREST
    elif name == "ford":
        g[26:34, :] = RIVER  # a wide river...
        for y0, y1 in ((5, 7), (19, 21), (33, 35)):  # ...with three narrow bridges
            g[26:34, y0:y1] = BRIDGE
        _sym(g, 21, 24, 11, 16, FOREST)  # small woods on the near banks
        _sym(g, 21, 24, 24, 29, FOREST)
    elif name == "central rocks":
        g[25:35, 14:26] = ROCKS  # a rock mass in the centre
        _sym(g, 20, 22, 6, 8, ROCKS)  # and rock pillars on both sides
        _sym(g, 20, 22, 32, 34, ROCKS)
        _sym(g, 23, 25, 0, 4, FOREST)
        _sym(g, 23, 25, 36, 40, FOREST)
    elif name == "forest maze":
        # Rock walls with gaps at alternate ends force a zig-zag through woods.
        _sym(g, 21, 23, 0, 28, ROCKS)  # first wall, open at the bottom
        g[29:31, 12:40] = ROCKS  # central wall, open at the top
        _sym(g, 23, 29, 28, 40, FOREST)  # the slow way round the first wall
        _sym(g, 23, 29, 0, 12, FOREST)
        _sym(g, 25, 29, 12, 28, FOREST)
    elif name == "island":
        g[22:38, 8:32] = RIVER  # a river ring...
        g[24:36, 10:30] = PLAIN  # ...around an island
        g[22:24, 19:21] = BRIDGE  # one bridge on each side
        g[36:38, 19:21] = BRIDGE
        g[27:33, 14:26] = FOREST  # a wood on the island
    elif name == "double river":
        _sym(g, 20, 22, 0, 40, RIVER)  # a river in front of each zone
        for y0, y1 in ((4, 6), (34, 36)):  # bridges near the edges only
            _sym(g, 20, 22, y0, y1, BRIDGE)
        g[26:34, 14:26] = FOREST  # a wood in the middle
    else:
        raise KeyError(f"unknown map {name!r}")
    assert t.is_symmetric()
    return t


MAP_PRESETS = [
    "open field", "river crossing", "twin woods", "rocky pass", "forest river", "deep forest",
    "ford", "central rocks", "forest maze", "island", "double river",
]
