"""Scatters rocks at random over the Stone Pond world: small boulders, a few bigger ones,
flat slabs and long winding ridges. About half of them crowd around the three food
sources, the rest are spread over the whole map. The amount of rock is given as a budget
of objects (one object per unit of area), because the simulation speed depends on it.

It expects a world that holds only the three rock walls drawn by 'walls.py 267500' and
keeps their passages open.

Usage: python scatter.py plan <budget> [seed]     print what would be drawn
       python scatter.py build <budget> [seed]    draw it
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP
from rocks import W, H, POND, ROCK_COLOR, rock_points
from walls import WALL_DIRECTIONS, make_wall

WALL_SEED = 267500
# Food sources: (x, y, radius of the source area, share of the nearby rocks)
SOURCES = [(1294, 2675, 95, 0.4), (4340, 983, 58, 0.28), (5130, 3656, 75, 0.32)]
NEAR_SOURCES, NEAR_CENTRE = 0.65, 0.08    # for boulders; the rest is spread evenly over the map
SPREAD = 430                              # how far the crowd around a source reaches
# Share of the budget for each kind of rock
SHARES = {"ridge": 0.35, "slab": 0.12, "small": 0.43, "medium": 0.1}
LONG_CLEAR = 650                          # long rocks stay this far from a food source ...
LONG_NEAR_MAX = 1                         # ... except for 0 to this many per source
EDGE = 30
SIZE = 1.4                                # scales every rock; bigger rocks means fewer of them for the same budget


def area(pts):
    return abs(sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))) / 2


def walls():
    """Replays walls.py: returns (circles covering the walls, circles covering their gaps)."""
    rng = random.Random(WALL_SEED)
    solid, gaps = [], []
    for deg in WALL_DIRECTIONS:
        polygons, boulders = make_wall(deg, rng)
        previous_end = None
        for pts in polygons:
            rng.uniform(55, 105)
            left = pts[:len(pts) // 2]
            solid += [(x, y, 22) for x, y in pts]
            if previous_end:
                gaps.append(((previous_end[0] + left[0][0]) / 2, (previous_end[1] + left[0][1]) / 2, 125))
            previous_end = left[-1]
        for x, y, r in boulders:
            rock_points(x, y, r, rng)
            rng.uniform(45, 120)
            solid.append((x, y, r))
    return solid, gaps


def place(rng, long=False):
    """A random spot: crowded around the food sources, some near the centre, the rest anywhere.
    Long rocks are not drawn towards the food sources."""
    roll = rng.random()
    if long:
        roll = 1 if roll > 0.15 else NEAR_SOURCES
    if roll < NEAR_SOURCES:
        sx, sy, sr, _ = rng.choices(SOURCES, [s[3] for s in SOURCES])[0]
        d = sr + 45 + abs(rng.gauss(0, SPREAD))
        a = rng.uniform(0, 2 * math.pi)
        return sx + d * math.cos(a), sy + d * math.sin(a)
    if roll < NEAR_SOURCES + NEAR_CENTRE:
        return rng.gauss(POND[0], 450), rng.gauss(POND[1], 450)
    return rng.uniform(0, W), rng.uniform(0, H)


def ridge(x, y, rng):
    """A long, slightly winding rock: returns (polygon, covering circles)."""
    length = rng.triangular(110, 420, 160) * SIZE
    half = rng.uniform(3.2, 6.5) * SIZE
    heading = rng.uniform(0, 2 * math.pi)
    bend = rng.uniform(-0.05, 0.05)
    step = 15
    n = max(4, int(length / step))
    spine = [(0.0, 0.0)]
    for _ in range(n):
        heading += bend + rng.gauss(0, 0.06)
        px, py = spine[-1]
        spine.append((px + step * math.cos(heading), py + step * math.sin(heading)))
    mx, my = spine[len(spine) // 2]
    spine = [(x + px - mx, y + py - my) for px, py in spine]
    left, right, circles = [], [], []
    for i, (px, py) in enumerate(spine):
        ax, ay = spine[max(i - 1, 0)]
        bx, by = spine[min(i + 1, n)]
        tx, ty = bx - ax, by - ay
        norm = math.hypot(tx, ty)
        nx, ny = -ty / norm, tx / norm
        taper = 0.3 + 0.7 * max(0.0, math.sin(math.pi * i / n)) ** 0.6
        wl, wr = (half * taper * rng.uniform(0.7, 1.3) for _ in range(2))
        left.append([round(px + wl * nx, 1), round(py + wl * ny, 1)])
        right.append([round(px - wr * nx, 1), round(py - wr * ny, 1)])
        circles.append((px, py, half + 4))
    return left + right[::-1], circles


def boulder(x, y, radius, rng, stretch=None):
    tilt = rng.uniform(0, math.pi)
    pts = rock_points(x, y, radius, rng, stretch, tilt)
    if stretch is None or stretch > 0.6:
        return pts, [(x, y, radius)]
    # a flat slab is covered by a row of circles along its long side
    k, r = 5, radius * stretch * 1.1
    return pts, [(x + (i - 2) * radius * 0.45 * math.cos(tilt), y + (i - 2) * radius * 0.45 * math.sin(tilt), r)
                 for i in range(k)]


def generate(budget, seed):
    rng = random.Random(seed)
    wall_circles, gap_circles = walls()
    blocked = gap_circles + [(sx, sy, sr + 40) for sx, sy, sr, _ in SOURCES]
    taken = list(wall_circles)

    def free(pts, circles, margin):
        if any(not (EDGE < px < W - EDGE and EDGE < py < H - EDGE) for px, py in pts):
            return False
        for cx, cy, cr in circles:
            if any(math.hypot(cx - bx, cy - by) < cr + br for bx, by, br in blocked):
                return False
            if any(abs(cx - ox) < cr + orad + margin and math.hypot(cx - ox, cy - oy) < cr + orad + margin
                   for ox, oy, orad in taken):
                return False
        return True

    makers = {
        "ridge": lambda x, y: ridge(x, y, rng),
        "slab": lambda x, y: boulder(x, y, rng.uniform(26, 58) * SIZE, rng, rng.uniform(0.22, 0.4)),
        "medium": lambda x, y: boulder(x, y, rng.uniform(22, 36) * SIZE, rng),
        "small": lambda x, y: boulder(x, y, rng.triangular(6, 19, 9) * SIZE, rng),
    }
    quota = [rng.randint(0, LONG_NEAR_MAX) for _ in SOURCES]   # long rocks allowed near each source

    def long_allowed(circles):
        near = [i for i, (sx, sy, _, _) in enumerate(SOURCES)
                if any(math.hypot(cx - sx, cy - sy) < LONG_CLEAR for cx, cy, _ in circles)]
        if any(quota[i] < 1 for i in near):
            return False
        for i in near:
            quota[i] -= 1
        return True

    rocks = []
    for kind in ("ridge", "slab", "medium", "small"):          # big pieces first, pebbles fill in
        left, tries = budget * SHARES[kind], 0
        while left > 0 and tries < 40000:
            tries += 1
            long = kind in ("ridge", "slab")
            pts, circles = makers[kind](*place(rng, long))
            if not free(pts, circles, 10 if kind == "small" else 18):
                continue
            if long and not long_allowed(circles):
                continue
            taken += circles
            left -= area(pts)
            rocks.append((kind, pts, round(rng.uniform(45, 120))))
    return rocks


def main():
    mode, budget = sys.argv[1], float(sys.argv[2])
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else random.randrange(10**6)
    rocks = generate(budget, seed)
    for kind in SHARES:
        mine = [area(p) for k, p, _ in rocks if k == kind]
        print(f"{kind:7s} {len(mine):4d} rocks, about {sum(mine):8.0f} objects")
    near = sum(1 for _, p, _ in rocks
               if any(math.hypot(p[0][0] - sx, p[0][1] - sy) < 700 for sx, sy, _, _ in SOURCES))
    print(f"seed {seed}: {len(rocks)} rocks, {near} of them within 700 of a food source")
    if mode != "build":
        return
    alien = AlienMCP()
    for _, pts, energy in rocks:
        alien.call("create_polygon", {"points": pts, "color": ROCK_COLOR, "material": "solid",
                                      "is_static": True, "energy": energy})
    print("drawn")


if __name__ == "__main__":
    main()
