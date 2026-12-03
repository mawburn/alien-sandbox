"""Draws natural-looking rocks (irregular static solid polygons) into ALIEN.

Usage: python rocks.py plan            print where the beam sources go (draws nothing)
       python rocks.py build [seed]    draw the first pass of rocks for the Stone Pond world
       python rocks.py more <seed>     second pass on top of 'build' with the same seed
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP

W, H = 6800, 5280
POND = (3400, 2640)
ROCK_COLOR = 9
# Pond lobes (tint layers): (x, y, core radius, fade-out radius)
LOBES = [(3400, 2640, 420, 180), (3880, 2400, 260, 150), (3020, 2960, 300, 150), (3640, 3120, 200, 130)]
# Circles that scattered rocks must stay out of: (x, y, radius)
KEEP_OUT = [
    (3400, 2640, 1200),   # pond; its shore rocks and beam canyons are placed separately
    (1474, 2795, 520),    # feeding grounds (mud core + a margin)
    (4280, 783, 520),
    (5330, 3756, 520),
]
# Directions (seen from the pond centre, y pointing down) the three beams come from
BEAM_DIRECTIONS = [math.atan2(-510, -550), math.atan2(-72, 897), math.atan2(740, -110)]


def shoreline(a):
    """Distance from the pond centre to the shoreline in direction a."""
    dx, dy = math.cos(a), math.sin(a)
    best = 0.0
    for lx, ly, core, fade in LOBES:
        r = core + 0.6 * fade
        ox, oy = lx - POND[0], ly - POND[1]
        along = ox * dx + oy * dy
        disc = r * r - (ox * ox + oy * oy - along * along)
        if disc >= 0:
            best = max(best, along + math.sqrt(disc))
    return best


def beams():
    """(source x, source y, direction towards the pond) for each beam."""
    out = []
    for a in BEAM_DIRECTIONS:
        d = shoreline(a) + 90
        out.append((POND[0] + d * math.cos(a), POND[1] + d * math.sin(a), a + math.pi))
    return out


def rock_points(cx, cy, radius, rng, stretch=None, tilt=None):
    """An irregular polygon around (cx, cy); stretch < 1 flattens it across the tilt direction."""
    n = rng.randint(8, 13)
    stretch = rng.uniform(0.7, 1.0) if stretch is None else stretch
    tilt = rng.uniform(0, math.pi) if tilt is None else tilt
    pts = []
    for i in range(n):
        a = (i + rng.uniform(-0.32, 0.32)) * 2 * math.pi / n
        r = radius * rng.uniform(0.72, 1.12)
        x, y = r * math.cos(a), r * math.sin(a) * stretch
        pts.append([round(cx + x * math.cos(tilt) - y * math.sin(tilt), 1),
                    round(cy + x * math.sin(tilt) + y * math.cos(tilt), 1)])
    return pts


def scattered(rng, count, occupied=(), sizes=(12, 15, 18, 22, 27, 33, 40, 50, 62, 78),
              weights=(3, 3, 3, 3, 2, 2, 2, 1, 1, 0.5)):
    """Random boulders over the map: many small, a few big, some with pebbles beside them."""
    rocks = [(x, y, r) for x, y, r, *_ in occupied]
    start = len(rocks)

    def free(x, y, r):
        if not (r + 40 < x < W - r - 40 and r + 40 < y < H - r - 40):
            return False
        if any(math.hypot(x - kx, y - ky) < kr + r for kx, ky, kr in KEEP_OUT):
            return False
        return all(math.hypot(x - ox, y - oy) > r + orad + 25 for ox, oy, orad in rocks)

    tries = 0
    while len(rocks) - start < count and tries < 20000:
        tries += 1
        r = rng.choices(sizes, weights)[0]
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        if not free(x, y, r):
            continue
        rocks.append((x, y, r))
        if r >= 33 and rng.random() < 0.6:
            for _ in range(rng.randint(1, 3)):
                pr = rng.choice([9, 11, 13, 16])
                a = rng.uniform(0, 2 * math.pi)
                d = r + pr + rng.uniform(28, 60)
                px, py = x + d * math.cos(a), y + d * math.sin(a)
                if free(px, py, pr):
                    rocks.append((px, py, pr))
    return [(x, y, r, None, None) for x, y, r in rocks[start:]]


def shore(rng):
    """Boulders along the pond's shoreline, leaving gaps and the beam paths open."""
    rocks = []
    a = rng.uniform(0, 0.5)
    while a < 2 * math.pi:
        if all(abs((a - b + math.pi) % (2 * math.pi) - math.pi) > 0.4 for b in BEAM_DIRECTIONS):
            r = rng.choice([18, 22, 28, 34, 42])
            d = shoreline(a) + r * 0.5 + rng.uniform(0, 50)
            rocks.append((POND[0] + d * math.cos(a), POND[1] + d * math.sin(a), r, None, None))
        a += rng.uniform(0.3, 0.7)
    return rocks


def beam_canyons(rng):
    """A small rock canyon around each beam source: two ragged walls and a cap behind it."""
    rocks = []
    for sx, sy, u in beams():
        ux, uy = math.cos(u), math.sin(u)
        nx, ny = -uy, ux
        for side in (-1, 1):
            rocks.append((sx + 45 * ux + side * 55 * nx, sy + 45 * uy + side * 55 * ny, 85, 0.3, u))
        rocks.append((sx - 62 * ux, sy - 62 * uy, 42, None, None))
    return rocks


def canyon_plugs(rng):
    """Small rocks that close the two back corners of each beam canyon."""
    rocks = []
    for sx, sy, u in beams():
        ux, uy = math.cos(u), math.sin(u)
        nx, ny = -uy, ux
        for side in (-1, 1):
            rocks.append((sx - 40 * ux + side * 52 * nx, sy - 40 * uy + side * 52 * ny, 30, None, None))
    return rocks


def draw_all(rocks, rng):
    alien = AlienMCP()
    for x, y, r, stretch, tilt in rocks:
        alien.call("create_polygon", {
            "points": rock_points(x, y, r, rng, stretch, tilt),
            "color": ROCK_COLOR,
            "material": "solid",
            "is_static": True,
            "energy": round(rng.uniform(45, 120)),
        })


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "plan"
    for sx, sy, u in beams():
        # ALIEN's radiation angle: 0 points up, 90 right, 180 down
        angle = math.degrees(math.atan2(math.cos(u), -math.sin(u)))
        print(f"beam source at ({sx:.0f}, {sy:.0f}), radiation angle {angle:.1f}")
    if mode not in ("build", "more"):
        return
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else random.randrange(10**6)
    rng = random.Random(seed)
    rocks = beam_canyons(rng) + shore(rng) + scattered(rng, 50)
    if mode == "more":
        # second pass on top of an earlier 'build' with the same seed: canyon plugs,
        # more shore rocks and more (larger) boulders, none overlapping the first pass
        rng2 = random.Random(seed + 1)
        extra_shore = [s for s in shore(rng2) + shore(rng2)
                       if all(math.hypot(s[0] - o[0], s[1] - o[1]) > s[2] + o[2] + 15 for o in rocks)]
        kept = []
        for s in extra_shore:
            if all(math.hypot(s[0] - o[0], s[1] - o[1]) > s[2] + o[2] + 15 for o in kept):
                kept.append(s)
        extra = canyon_plugs(rng2) + kept
        extra += scattered(rng2, 55, rocks + extra, sizes=(18, 22, 27, 33, 40, 50, 62, 80),
                           weights=(2, 3, 3, 3, 2, 1.5, 1, 0.5))
        draw_all(extra, rng2)
        print(f"seed {seed}: drew {len(extra)} more rocks ({len(kept)} on the shore)")
        return
    draw_all(rocks, rng)
    print(f"seed {seed}: drew {len(rocks)} rocks")


if __name__ == "__main__":
    main()
