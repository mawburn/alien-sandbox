"""Runs the moving parts of the Stone Pond world in one background process, quietly:
- the tornado (see tornado.py): the red circle turns inside the blue one, and the pair
  switches between holding and letting go;
- the drifting food source (see drifter.py): bounces off rocks, its push layer goes with it.

ALIEN lists every command it receives (log and console mode), so this sends as few as possible:
each tick one get_statistics and at most one set_parameters. Positions of things that move on
their own velocity are worked out from the time step; the real ones are read every RESYNC_TICKS.
Runs until the file 'world.stop' appears next to this script.

Usage: python world_driver.py
"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP
from rocks import W, H
import tornado as T
import drifter as D

HERE = os.path.dirname(os.path.abspath(__file__))
STOP_FILE = os.path.join(HERE, "world.stop")
LOG_FILE = os.path.join(HERE, "world.log")

TICK_S = 1.2
RESYNC_TICKS = 25          # read the real positions about every 30 s
STEPS_PER_S = 600          # rough guess of the speed, only for how far ahead to look for rocks


def log(msg):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def bounce(rocks, x, y, vx, vy, reach):
    """New velocity if the disc at (x, y) is within `reach` of a rock and heading into it."""
    d, nx, ny = rocks.nearest(x % W, y % H)
    towards = vx * nx + vy * ny
    if d >= reach or towards >= 0:
        return None
    # D.bounce bounces whenever it is closer than its radius; pretend we are touching
    saved, D.RADIUS = D.RADIUS, 1e9
    try:
        return D.bounce(rocks, x, y, vx, vy)
    finally:
        D.RADIUS = saved


class Mover:
    """Something that travels on its own velocity: position worked out from the time step."""
    def __init__(self, loc, step):
        self.loc = loc["location"]
        self.base, self.v, self.step0 = list(loc["position"]), list(loc["velocity"]), step

    def at(self, step):
        return [self.base[0] + self.v[0] * (step - self.step0), self.base[1] + self.v[1] * (step - self.step0)]

    def turn(self, step, v):
        self.base, self.v, self.step0 = self.at(step), list(v), step


def phase_changes(locs, hold):
    phase = {n: s[:2] for n, s in T.SETTINGS.items()} if hold else T.RELEASE
    ch = []
    for name, (strength, drift) in phase.items():
        loc = locs[name]["location"]
        ch += [{"path": "Force field.Field type.Radial.Strength", "location": loc, "value": strength},
               {"path": "Force field.Field type.Radial.Drift angle", "location": loc, "value": drift}]
    return ch


def main():
    rocks = D.Rocks()
    alien = AlienMCP()
    log("started")
    locs, tick, holding = None, 0, None
    while not os.path.exists(STOP_FILE):
        try:
            step = alien.call("get_statistics", {})["time_step"]
            ch = []
            if locs is None or tick % RESYNC_TICKS == 0:
                locs = {l.get("name"): l for l in alien.call("list_locations")["locations"]}
                blue, source = Mover(locs[T.IN], step), Mover(locs[D.NAME], step)
                push = locs.get(D.PUSH_NAME)
                if push and (push["velocity"] != locs[D.NAME]["velocity"]
                             or math.hypot(*(p - q for p, q in zip(push["position"], source.base))) > 2):
                    ch += [{"path": "Location.Velocity (x,y)", "location": push["location"], "value": source.v},
                           {"path": "Location.Position (x,y)", "location": push["location"], "value": source.base}]
            tick += 1

            # tornado: hold or let go, and the red circle turns inside the blue one
            hold = step % (T.HOLD_STEPS + T.RELEASE_STEPS) < T.HOLD_STEPS
            if hold != holding:
                ch += phase_changes(locs, hold)
                holding = hold
            ax, ay = blue.at(step)
            phi = -2 * math.pi * (step % T.STEPS_PER_TURN) / T.STEPS_PER_TURN
            ch.append({"path": "Location.Position (x,y)", "location": locs[T.OUT]["location"],
                       "value": [round((ax + T.GAP * math.cos(phi)) % W, 1),
                                 round((ay + T.GAP * math.sin(phi)) % H, 1)]})

            # drifting source: look as far ahead as it travels in a tick
            x, y = source.at(step)
            reach = D.RADIUS + math.hypot(*source.v) * STEPS_PER_S * TICK_S
            new = bounce(rocks, x, y, *source.v, reach)
            if new:
                v = [round(new[0], 4), round(new[1], 4)]
                source.turn(step, v)
                ch.append({"path": "Location.Velocity (x,y)", "location": source.loc, "value": v})
                if push:
                    ch.append({"path": "Location.Velocity (x,y)", "location": push["location"], "value": v})
                log(f"bounce at ({x % W:.0f}, {y % H:.0f})")

            alien.call("set_parameters", {"changes": ch})
        except Exception as e:
            log(f"error: {e!r}; reconnecting")
            locs = None
            time.sleep(3)
            try:
                alien = AlienMCP()
            except Exception as e2:
                log(f"reconnect failed: {e2!r}")
        time.sleep(TICK_S)
    if holding is False:                                   # leave the tornado in its normal state
        locs = {l.get("name"): l for l in alien.call("list_locations")["locations"]}
        alien.call("set_parameters", {"changes": phase_changes(locs, True)})
    os.remove(STOP_FILE)
    log("stop file found, stopped")


if __name__ == "__main__":
    main()
