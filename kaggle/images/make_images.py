"""Draw the Kaggle competition images (SVG) in the game's own style.

    uv run python kaggle/images/make_images.py

Writes three options of each next to this file: card_a/b/c.svg (2:1,
1120×560) and square_a/b/c.svg (512×512). A: the battlefield; B: the price
tag; C: blue versus red.
Units use the game's shapes: militia circle, pikeman square, slinger
triangle, rider oval; colours match web/shared.js.
"""

from __future__ import annotations

import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAIN, FOREST, RIVER, BRIDGE, ROCKS = "#dfe4cc", "#7fa060", "#6fa3cf", "#b08a5a", "#9a958c"
TEAM = ["#2f5fb8", "#c2412f"]
DARK = ["#1c3a73", "#7a2519"]
RADIUS = {"M": 0.40, "P": 0.50, "S": 0.40, "R": 0.60}


def unit(kind: str, x: float, y: float, team: int, s: float = 1.0) -> str:
    """One unit facing the enemy (blue faces right, red faces left)."""
    r = RADIUS[kind] * s
    fx = 1 if team == 0 else -1
    style = f'fill="{TEAM[team]}" stroke="{DARK[team]}" stroke-width="{0.14 * r:.3f}"'
    if kind == "P":  # square, with its pike
        h = r * 0.88
        pike = (f'<line x1="{x - fx * r * 0.4:.3f}" y1="{y:.3f}" x2="{x + fx * r * 2.6:.3f}" y2="{y:.3f}" '
                f'stroke="#5a4630" stroke-width="{0.18 * r:.3f}" stroke-linecap="round"/>')
        return pike + f'<rect x="{x - h:.3f}" y="{y - h:.3f}" width="{2 * h:.3f}" height="{2 * h:.3f}" {style}/>'
    if kind == "S":  # triangle pointing at the enemy
        R = r * 1.25
        pts = " ".join(f"{x + fx * R * math.cos(a):.3f},{y + R * math.sin(a):.3f}"
                       for a in (0, 2 * math.pi / 3, 4 * math.pi / 3))
        return f'<polygon points="{pts}" {style}/>'
    if kind == "R":  # oval, long along the facing
        return f'<ellipse cx="{x:.3f}" cy="{y:.3f}" rx="{r * 1.15:.3f}" ry="{r * 0.78:.3f}" {style}/>'
    return f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{r:.3f}" {style}/>'


def block(kind: str, x0: float, y0: float, cols: int, rows: int, team: int, gap: float | None = None, s: float = 1.0):
    g = gap or (2 * RADIUS[kind] * s + 0.35)
    return [unit(kind, x0 + c * g * (1 if team == 0 else -1), y0 + r * g, team, s) for c in range(cols) for r in range(rows)]


def rect(x, y, w, h, fill, rx=0.0):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" rx="{rx}"/>'


def forest(x, y, w, h):
    """A forest patch: a block plus a few darker tree tops."""
    out = [rect(x, y, w, h, FOREST, 0.35)]
    for i in range(int(w)):
        for j in range(int(h)):
            if (i * 7 + j * 3) % 4 == 0:
                out.append(f'<circle cx="{x + i + 0.5}" cy="{y + j + 0.5}" r="0.32" fill="#5f8545"/>')
    return out


def shot(x0, y0, x1, y1, team, t):
    """A projectile at fraction t of its arc from (x0, y0) to (x1, y1), with a faint trail."""
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2 - 5.0
    px = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * mx + t * t * x1
    py = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * my + t * t * y1
    return (f'<path d="M{x0},{y0} Q{mx},{my} {x1},{y1}" fill="none" stroke="{TEAM[team]}" stroke-width="0.07" '
            f'stroke-dasharray="0.25 0.35" opacity="0.45"/>'
            f'<circle cx="{px:.3f}" cy="{py:.3f}" r="0.17" fill="{DARK[team]}"/>')


def battlefield(w: int, h: int, river_x: float, bridge: tuple[float, float]) -> list[str]:
    out = [rect(0, 0, w, h, PLAIN)]
    # Grid lines, faint, every 5 cells.
    for gx in range(5, w, 5):
        out.append(f'<line x1="{gx}" y1="0" x2="{gx}" y2="{h}" stroke="#000" stroke-opacity="0.04" stroke-width="0.06"/>')
    for gy in range(5, h, 5):
        out.append(f'<line x1="0" y1="{gy}" x2="{w}" y2="{gy}" stroke="#000" stroke-opacity="0.04" stroke-width="0.06"/>')
    out.append(rect(river_x, 0, 2, h, RIVER))
    out.append(rect(river_x - 0.2, bridge[0], 2.4, bridge[1] - bridge[0], BRIDGE))
    for k in range(int(bridge[0]) + 1, int(bridge[1])):  # bridge planks
        out.append(f'<line x1="{river_x - 0.2}" y1="{k}" x2="{river_x + 2.2}" y2="{k}" stroke="#8a6a42" stroke-width="0.08"/>')
    return out


def svg(width_px: int, height_px: int, vb_w: float, vb_h: float, body: list[str]) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_px}" height="{height_px}" '
            f'viewBox="0 0 {vb_w} {vb_h}">\n' + "\n".join(body) + "\n</svg>\n")


def card() -> str:
    W, H = 60, 30
    b = battlefield(W, H, 29, (12, 18))
    b += forest(19, 2, 4, 5) + forest(37, 2, 4, 5) + forest(19, 23, 4, 5) + forest(37, 23, 4, 5)
    b += [rect(12, 24, 2, 2, ROCKS, 0.3), rect(46, 24, 2, 2, ROCKS, 0.3), rect(13, 25, 2, 1.5, ROCKS, 0.3),
          rect(45, 25, 2, 1.5, ROCKS, 0.3)]
    # Blue: a pike line, slingers behind, riders on the flank, a few militia.
    b += block("P", 14, 10, 2, 9, 0)
    b += block("S", 9, 11, 1, 8, 0)
    b += block("R", 16, 3, 2, 3, 0)
    b += block("M", 10, 21, 3, 2, 0)
    # Red: a militia horde, pikemen, slingers, riders: a different army for the same price.
    b += block("M", 46, 9, 4, 11, 1)
    b += block("S", 52, 11, 1, 8, 1)
    b += block("R", 43, 4, 2, 2, 1)
    b += block("P", 44, 22, 2, 2, 1)
    # Shots in flight over the river.
    for k, (y0, y1, t) in enumerate([(12, 13, 0.55), (15, 16.5, 0.7), (17, 12, 0.4)]):
        b.append(shot(10, y0, 45, y1, 0, t))
    for y0, y1, t in [(13, 15, 0.5), (16, 11, 0.62)]:
        b.append(shot(52, y0, 15, y1, 1, t))
    # Title band.
    b.append(f'<rect x="0" y="{H - 6.2}" width="{W}" height="6.2" fill="#2b2a27" opacity="0.82"/>')
    b.append(f'<text x="2" y="{H - 2.3}" font-family="system-ui, -apple-system, Segoe UI, sans-serif" '
             f'font-size="3" font-weight="800" letter-spacing="0.25" fill="#fbfaf6">ARMIESGAME</text>')
    b.append(f'<text x="{W - 2}" y="{H - 2.35}" text-anchor="end" font-family="system-ui, -apple-system, Segoe UI, sans-serif" '
             f'font-size="1.9" fill="#e9e4d6">Beat Red with the cheapest army</text>')
    return svg(1120, 560, W, H, b)


def square() -> str:
    S = 20
    b = battlefield(S, S, 9, (7.5, 12.5))
    b += forest(5, 1, 3, 3) + forest(12, 16, 3, 3)
    b += [rect(13, 2, 2, 2, ROCKS, 0.3), rect(5, 16, 2, 2, ROCKS, 0.3)]
    b += block("P", 6.2, 7.6, 1, 4, 0, s=1.25, gap=1.55)
    b += block("S", 3.2, 8.4, 1, 3, 0, s=1.25, gap=1.6)
    b += block("R", 13.8, 7.4, 1, 3, 1, s=1.25, gap=1.9)
    b += block("M", 16.6, 7.0, 1, 5, 1, s=1.25, gap=1.4)
    b.append(shot(3.5, 9.2, 13.5, 10.2, 0, 0.58))
    return svg(512, 512, S, S, b)


FONT = 'font-family="system-ui, -apple-system, Segoe UI, sans-serif"'
INK, CREAM = "#2b2a27", "#fbfaf6"
NAMES = {"M": "militia", "P": "pikeman", "S": "slinger", "R": "rider"}
COSTS = {"M": 1, "P": 3, "S": 3, "R": 5}


def text(x, y, t, size, fill, weight=400, anchor="start", extra=""):
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" font-weight="{weight}" '
            f'text-anchor="{anchor}" fill="{fill}" {extra}>{t}</text>')


def tag(x, y, w, h, fill, angle=0.0):
    """A price tag: a rectangle with a pointed left end and a hole."""
    n = h / 2
    d = (f"M{x + n},{y} H{x + w} Q{x + w + 0.6},{y} {x + w + 0.6},{y + 0.6} V{y + h - 0.6} "
         f"Q{x + w + 0.6},{y + h} {x + w},{y + h} H{x + n} L{x},{y + h / 2} Z")
    cx, cy = x + n * 0.9, y + h / 2
    return (f'<g transform="rotate({angle} {x + w / 2} {y + h / 2})"><path d="{d}" fill="{fill}"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{h * 0.09}" fill="{INK}"/></g>')


def card_b() -> str:
    W, H = 60, 30
    b = [rect(0, 0, W, H, INK)]
    b.append(text(4, 12.5, "ARMIESGAME", 4.3, CREAM, 800, extra='letter-spacing="0.3"'))
    b.append(text(4, 17.6, "Win for less.", 3.0, "#e9c46a", 600))
    b.append(text(4, 21.4, "Beat each Red army with the cheapest Blue army you can.", 1.35, "#b9b3a6"))
    b.append(text(4, 25.4, "1,000 scenarios · 11 maps · fully deterministic battles", 1.2, "#8f897c"))
    # Price list: the four units, each on a tag with its cost.
    for i, k in enumerate("MPSR"):
        y = 3.6 + i * 6.0
        b.append(tag(40.5, y, 16.5, 4.4, CREAM, angle=-4 + 2.5 * i))
        b.append(f'<g transform="rotate({-4 + 2.5 * i} 48.5 {y + 2.2})">'
                 + unit(k, 45.2, y + 2.2, 0, s=2.0)
                 + text(48.6, y + 2.75, NAMES[k], 1.3, INK, 500)
                 + text(56.6, y + 3.1, str(COSTS[k]), 2.4, "#c2412f", 800, "end") + "</g>")
    return svg(1120, 560, W, H, b)


def square_b() -> str:
    S = 20
    b = [rect(0, 0, S, S, INK)]
    b.append(tag(2.2, 5.0, 15.2, 10, CREAM, angle=-12))
    g = '<g transform="rotate(-12 10 10)">'
    for (k, x, y) in [("M", 9.8, 8.0), ("S", 14.6, 8.0), ("P", 9.4, 12.2), ("R", 14.6, 12.2)]:
        g += unit(k, x, y, 0, s=2.2)
    b.append(g + "</g>")
    return svg(512, 512, S, S, b)


def card_c() -> str:
    W, H = 60, 30
    b = [rect(0, 0, W, H, "#e3e8f2"),
         f'<polygon points="34,0 {W},0 {W},{H} 26,{H}" fill="#f4e2dd"/>',
         f'<polygon points="33.4,0 34.6,0 26.6,{H} 25.4,{H}" fill="{RIVER}"/>']
    b += block("P", 12, 6, 2, 5, 0, s=2.0, gap=2.6)
    b += block("S", 5.5, 7.3, 1, 4, 0, s=2.0, gap=2.6)
    b += block("R", 18.5, 23.5, 2, 1, 0, s=2.0, gap=3.1)
    b += block("M", 48.5, 6, 3, 5, 1, s=2.0, gap=2.1)
    b += block("R", 54.5, 7.5, 1, 4, 1, s=2.0, gap=2.7)
    b += block("S", 41, 23.5, 3, 1, 1, s=2.0, gap=2.6)
    b.append(shot(6, 9, 45, 11, 0, 0.55).replace('stroke-width="0.07"', 'stroke-width="0.12"'))
    b.append(f'<rect x="17.8" y="11" width="24.4" height="8.6" rx="1" fill="{INK}" opacity="0.92"/>')
    b.append(text(30, 16.0, "ARMIESGAME", 2.6, CREAM, 800, "middle", 'letter-spacing="0.25"'))
    b.append(text(30, 18.4, "the cheapest army that still wins", 1.1, "#d8d2c4", 400, "middle"))
    return svg(1120, 560, W, H, b)


def square_c() -> str:
    S = 20
    b = [rect(0, 0, S, S, "#e3e8f2"),
         f'<polygon points="{S},0 {S},{S} 0,{S}" fill="#f4e2dd"/>' if False else
         f'<polygon points="13,0 {S},0 {S},{S} 7,{S}" fill="#f4e2dd"/>',
         f'<polygon points="12.4,0 13.6,0 7.6,{S} 6.4,{S}" fill="{RIVER}"/>']
    b.append(unit("P", 4.6, 6.0, 0, s=6.0))
    b.append(unit("S", 4.4, 14.6, 0, s=5.0))
    b.append(unit("M", 15.6, 5.6, 1, s=6.4))
    b.append(unit("R", 15.0, 14.6, 1, s=4.6))
    return svg(512, 512, S, S, b)


if __name__ == "__main__":
    for name, make in [("card_a", card), ("square_a", square), ("card_b", card_b), ("square_b", square_b),
                       ("card_c", card_c), ("square_c", square_c)]:
        (HERE / f"{name}.svg").write_text(make())
    print("wrote card_a/b/c.svg and square_a/b/c.svg in", HERE)
