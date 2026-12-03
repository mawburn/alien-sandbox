"""The current rock layout of the Stone Pond world: ONE winding rock wall between the West
and the North food source (it replaces the three walls of walls.py), plus the scattered
rocks of 'scatter.py 45500 51823' (minus any that would touch the new wall).

Usage: python divider.py plan     print what would be drawn
       python divider.py build    draw it into an ALIEN world without rocks
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP
from rocks import ROCK_COLOR
from scatter import generate, area

WEST, NORTH = (1294, 2675), (4340, 983)
BEFORE, AFTER = 1500, 1900      # how far the wall reaches from the midpoint, towards the top / the bottom
GAPS = 2                        # passages
GAP = 180
STEP = 34
SEED = 40417
ROCK_BUDGET, ROCK_SEED = 45500, 51823


def wall():
    """Returns (polygons, centre line points)."""
    rng = random.Random(SEED)
    mx, my = (WEST[0] + NORTH[0]) / 2, (WEST[1] + NORTH[1]) / 2
    dx, dy = NORTH[0] - WEST[0], NORTH[1] - WEST[1]
    length = math.hypot(dx, dy)
    ux, uy = -dy / length, dx / length          # along the wall: at right angles to the line between the sources
    if uy < 0:
        ux, uy = -ux, -uy
    nx, ny = -uy, ux
    amp, lam, ph, ph2 = rng.uniform(110, 170), rng.uniform(1100, 1700), rng.uniform(0, 6.28), rng.uniform(0, 6.28)

    def centre(d):
        off = amp * math.sin(2 * math.pi * d / lam + ph) + 35 * math.sin(2 * math.pi * d / 430 + ph2)
        return mx + d * ux + off * nx, my + d * uy + off * ny

    def normal(d):
        (x0, y0), (x1, y1) = centre(d - 5), centre(d + 5)
        tx, ty = x1 - x0, y1 - y0
        n = math.hypot(tx, ty)
        return -ty / n, tx / n

    d0, d1 = -BEFORE, AFTER
    gaps = [d0 + (d1 - d0) * ((i + 1) / (GAPS + 1) + rng.uniform(-0.06, 0.06)) for i in range(GAPS)]
    runs, start = [], d0
    for g in gaps:
        runs.append((start, g - GAP / 2))
        start = g + GAP / 2
    runs.append((start, d1))
    polygons, line = [], []
    for s, e in runs:
        left, right = [], []
        d = s
        bulge_until, bulge = -1, 0
        while d <= e:
            if d > bulge_until and rng.random() < 0.06:
                bulge_until, bulge = d + rng.uniform(60, 120), rng.uniform(8, 14)
            extra = bulge if d <= bulge_until else 0
            ends = min(1.0, (d - s + 12) / 60, (e - d + 12) / 60)
            cx, cy = centre(d)
            px, py = normal(d)
            wl = (rng.uniform(6, 15) + extra) * ends * 0.5
            wr = (rng.uniform(6, 15) + extra) * ends * 0.5
            left.append([round(cx + wl * px, 1), round(cy + wl * py, 1)])
            right.append([round(cx - wr * px, 1), round(cy - wr * py, 1)])
            line.append((cx, cy))
            d += STEP * rng.uniform(0.75, 1.25)
        polygons.append(left + right[::-1])
    line += [centre(g + t) for g in gaps for t in (-60, 0, 60)]      # keep the passages clear as well
    return polygons, line


def layout():
    """(wall polygons, scattered rocks as (kind, points, energy))."""
    polygons, line = wall()
    rocks = [r for r in generate(ROCK_BUDGET, ROCK_SEED)
             if all(math.hypot(px - lx, py - ly) > 45 for px, py in r[1] for lx, ly in line)]
    return polygons, rocks


def main():
    polygons, rocks = layout()
    total = len(generate(ROCK_BUDGET, ROCK_SEED))
    print(f"wall: {len(polygons)} pieces, about {sum(area(p) for p in polygons) * 1.155:.0f} objects, "
          f"from {polygons[0][0]} to {polygons[-1][len(polygons[-1]) // 2 - 1]}")
    print(f"rocks: {len(rocks)} of {total} kept")
    if len(sys.argv) < 2 or sys.argv[1] != "build":
        return
    alien = AlienMCP()
    rng = random.Random(SEED + 1)
    for pts in polygons:
        alien.call("create_polygon", {"points": pts, "color": ROCK_COLOR, "material": "solid",
                                      "is_static": True, "energy": round(rng.uniform(55, 105))})
    for _, pts, energy in rocks:
        alien.call("create_polygon", {"points": pts, "color": ROCK_COLOR, "material": "solid",
                                      "is_static": True, "energy": energy})
    print("drawn")


if __name__ == "__main__":
    main()
