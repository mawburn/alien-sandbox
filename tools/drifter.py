"""Makes the 'Drifter' food source bounce off the rocks of the Stone Pond world.

ALIEN moves the source by itself with its velocity (and wraps it around the world edges),
but a source is only a spot on the map and would pass straight through rocks. This script
watches its position and, when its disc touches a rock, turns its velocity around like a
ball bouncing off (with a little random scatter), keeping the speed.

It knows the rocks from divider.py (the wall and the scattered rocks).
Runs until the file 'drifter.stop' appears next to this script.

Usage: python drifter.py          run the bouncing
       python drifter.py spot     print a random start position that is clear of rocks
"""
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP
from rocks import W, H, rock_points
from walls import WALL_DIRECTIONS, make_wall
from scatter import WALL_SEED, generate

HERE = os.path.dirname(os.path.abspath(__file__))
STOP_FILE = os.path.join(HERE, "drifter.stop")
LOG_FILE = os.path.join(HERE, "drifter.log")

NAME = "Drifter"
PUSH_NAME = "Drifter push"   # optional layer kept centred on the source
RADIUS = 45            # the disc of the source
SPEED = 0.065          # same as the storm: length of (0.06, -0.025)
SCATTER_DEG = 20       # random change of direction on each bounce
ROCK_BUDGET, ROCK_SEED = 45500, 51823
TICK_S = 0.6           # every check is a line in ALIEN's log; at ~550 steps/s the source moves ~20 per check
CELL = 200             # size of the lookup grid


def log(msg):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def rock_polygons():
    from divider import layout
    wall, rocks = layout()
    return wall + [pts for _, pts, _ in rocks]


class Rocks:
    def __init__(self):
        self.polygons = rock_polygons()
        self.grid = {}
        reach = RADIUS + 30
        for index, pts in enumerate(self.polygons):
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            for gx in range(int((min(xs) - reach) // CELL), int((max(xs) + reach) // CELL) + 1):
                for gy in range(int((min(ys) - reach) // CELL), int((max(ys) + reach) // CELL) + 1):
                    self.grid.setdefault((gx, gy), []).append(index)

    def nearest(self, x, y):
        """(distance to the nearest rock outline, unit vector pointing away from that rock)."""
        best = (1e9, 0.0, 0.0)
        for index in self.grid.get((int(x // CELL), int(y // CELL)), []):
            pts = self.polygons[index]
            inside = False
            near = (1e9, 0.0, 0.0)
            for i in range(len(pts)):
                (ax, ay), (bx, by) = pts[i - 1], pts[i]
                if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                    inside = not inside
                dx, dy = bx - ax, by - ay
                t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ((dx * dx + dy * dy) or 1)))
                px, py = ax + t * dx, ay + t * dy
                d = math.hypot(x - px, y - py)
                if d < near[0]:
                    near = (d, (x - px) / (d or 1), (y - py) / (d or 1))
            if inside:                                   # centre inside a rock: head for the nearest way out
                near = (0.0, -near[1], -near[2])
            if near[0] < best[0]:
                best = near
        return best


def bounce(rocks, x, y, vx, vy):
    """New velocity if the disc at (x, y) is running into a rock, else None."""
    d, nx, ny = rocks.nearest(x % W, y % H)
    towards = vx * nx + vy * ny
    if d >= RADIUS or towards >= 0:
        return None
    vx, vy = vx - 2 * towards * nx, vy - 2 * towards * ny
    turn = math.radians(random.uniform(-SCATTER_DEG, SCATTER_DEG))
    vx, vy = vx * math.cos(turn) - vy * math.sin(turn), vx * math.sin(turn) + vy * math.cos(turn)
    if vx * nx + vy * ny <= 0:                            # the scatter must not turn it back into the rock
        vx, vy = nx, ny
    length = math.hypot(vx, vy)
    return vx * SPEED / length, vy * SPEED / length


def free_spot(rocks, clearance=RADIUS + 60):
    while True:
        x, y = random.uniform(200, W - 200), random.uniform(200, H - 200)
        if rocks.nearest(x, y)[0] > clearance:
            return x, y


def find(alien):
    for loc in alien.call("list_locations")["locations"]:
        if loc.get("name") == NAME:
            return loc
    raise RuntimeError(f"no radiation source named '{NAME}'")


def main():
    rocks = Rocks()
    if len(sys.argv) > 1 and sys.argv[1] == "spot":
        x, y = free_spot(rocks)
        a = random.uniform(0, 2 * math.pi)
        print(f"{x:.0f} {y:.0f} {SPEED * math.cos(a):.4f} {SPEED * math.sin(a):.4f}")
        return
    alien = AlienMCP()
    log(f"started, {len(rocks.polygons)} rocks known")
    while not os.path.exists(STOP_FILE):
        try:
            locs = {l.get("name"): l for l in alien.call("list_locations")["locations"]}
            loc = locs[NAME]
            changes = []
            velocity = loc["velocity"]
            new = bounce(rocks, *loc["position"], *velocity)
            if new:
                velocity = [round(new[0], 4), round(new[1], 4)]
                changes.append({"path": "Location.Velocity (x,y)", "location": loc["location"], "value": velocity})
                log(f"bounce at ({loc['position'][0]:.0f}, {loc['position'][1]:.0f})")
            push = locs.get(PUSH_NAME)          # the layer that pushes things away travels with the source
            if push:
                if new or push["velocity"] != velocity:
                    changes.append({"path": "Location.Velocity (x,y)", "location": push["location"], "value": velocity})
                if math.hypot(push["position"][0] - loc["position"][0], push["position"][1] - loc["position"][1]) > 2:
                    changes.append({"path": "Location.Position (x,y)", "location": push["location"],
                                    "value": loc["position"]})
            if changes:
                alien.call("set_parameters", {"changes": changes})
        except Exception as e:
            log(f"error: {e!r}; reconnecting")
            time.sleep(3)
            try:
                alien = AlienMCP()
            except Exception as e2:
                log(f"reconnect failed: {e2!r}")
        time.sleep(TICK_S)
    os.remove(STOP_FILE)
    log("stop file found, stopped")


if __name__ == "__main__":
    main()
