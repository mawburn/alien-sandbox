"""Draws three winding rock walls from the pond's shore towards the map edges, splitting
the Stone Pond world into three sections (one feeding ground each). Every wall is a ragged
ribbon of static rock with a few gaps so creatures can cross.

Usage: python walls.py [seed]
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP
from rocks import POND, W, H, ROCK_COLOR, rock_points, shoreline

# Directions of the walls seen from the pond centre (degrees, 0 = east, 90 = south):
# each one runs midway between two feeding grounds.
WALL_DIRECTIONS = [102, 235, 342.5]
GAP = 180            # width of a passage
STEP = 34            # distance between outline points along the wall
THICKNESS = 0.5      # 1 = the original walls (12-30 thick), 0.5 = half as thick


def edge_distance(a):
    dx, dy = math.cos(a), math.sin(a)
    limits = []
    if dx:
        limits.append(((W if dx > 0 else 0) - POND[0]) / dx)
    if dy:
        limits.append(((H if dy > 0 else 0) - POND[1]) / dy)
    return min(l for l in limits if l > 0)


def make_wall(deg, rng):
    """Returns (ribbon polygons, boulders) for one wall."""
    a = math.radians(deg)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    d0, d1 = shoreline(a) + 110, edge_distance(a) - 200
    amp, lam, ph = rng.uniform(110, 170), rng.uniform(1100, 1700), rng.uniform(0, 6.28)
    ph2 = rng.uniform(0, 6.28)

    def centre(d):
        taper = min(1.0, (d - d0) / 300)
        off = taper * (amp * math.sin(2 * math.pi * d / lam + ph) + 35 * math.sin(2 * math.pi * d / 430 + ph2))
        return POND[0] + d * ux + off * nx, POND[1] + d * uy + off * ny

    def normal(d):
        (x0, y0), (x1, y1) = centre(d - 5), centre(d + 5)
        tx, ty = x1 - x0, y1 - y0
        length = math.hypot(tx, ty)
        return -ty / length, tx / length

    count = 2 if d1 - d0 < 2000 else 3
    gaps = [d0 + (d1 - d0) * ((i + 1) / (count + 1) + rng.uniform(-0.06, 0.06)) for i in range(count)]
    runs, start = [], d0
    for g in gaps:
        runs.append((start, g - GAP / 2))
        start = g + GAP / 2
    runs.append((start, d1))

    polygons, boulders = [], []
    for s, e in runs:
        left, right = [], []
        d = s
        bulge_until, bulge = -1, 0
        while d <= e:
            if d > bulge_until and rng.random() < 0.06:          # an occasional thicker lump
                bulge_until, bulge = d + rng.uniform(60, 120), rng.uniform(8, 14)
            extra = bulge if d <= bulge_until else 0
            ends = min(1.0, (d - s + 12) / 60, (e - d + 12) / 60)   # the ends taper to a blunt tip
            cx, cy = centre(d)
            px, py = normal(d)
            wl = (rng.uniform(6, 15) + extra) * ends * THICKNESS
            wr = (rng.uniform(6, 15) + extra) * ends * THICKNESS
            left.append([round(cx + wl * px, 1), round(cy + wl * py, 1)])
            right.append([round(cx - wr * px, 1), round(cy - wr * py, 1)])
            d += STEP * rng.uniform(0.75, 1.25)
        polygons.append(left + right[::-1])
        for _ in range(rng.randint(1, 2)):                       # loose boulders beside the wall
            d = rng.uniform(s + 60, e - 60)
            cx, cy = centre(d)
            px, py = normal(d)
            r = rng.choice([14, 18, 22, 28])
            side = rng.choice([-1, 1]) * (r + rng.uniform(26, 50))
            boulders.append((cx + side * px, cy + side * py, r))
    return polygons, boulders


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else random.randrange(10**6)
    rng = random.Random(seed)
    alien = AlienMCP()
    total = 0
    for deg in WALL_DIRECTIONS:
        polygons, boulders = make_wall(deg, rng)
        for pts in polygons:
            alien.call("create_polygon", {"points": pts, "color": ROCK_COLOR, "material": "solid",
                                          "is_static": True, "energy": round(rng.uniform(55, 105))})
        for x, y, r in boulders:
            alien.call("create_polygon", {"points": rock_points(x, y, r, rng), "color": ROCK_COLOR,
                                          "material": "solid", "is_static": True,
                                          "energy": round(rng.uniform(45, 120))})
        total += len(polygons) + len(boulders)
    print(f"seed {seed}: drew {total} wall pieces")


if __name__ == "__main__":
    main()
