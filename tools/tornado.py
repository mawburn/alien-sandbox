"""The Stone Pond tornado: a blue circle that pulls things in, with a smaller red one circling
inside it that spins and flings them back out; they travel across the map together.

- 'Tornado in'  sucks things towards its middle while spinning (radial, inward drift).
- 'Tornado out' flings things away from its middle while spinning (radial, outward drift).
Things pulled into one get thrown out by the other as the pair turns, so nothing stays caught.

ALIEN moves both layers with the same velocity; this script keeps them side by side and turns
the pair around its midpoint (counter-clockwise on screen), counting time in simulation steps.
Runs until the file 'tornado.stop' appears next to this script.

Usage: python tornado.py setup    set both layers' shape, force and tint
       python tornado.py          run
"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP
from rocks import W, H

HERE = os.path.dirname(os.path.abspath(__file__))
STOP_FILE = os.path.join(HERE, "tornado.stop")
LOG_FILE = os.path.join(HERE, "tornado.log")

IN, OUT = "Tornado in", "Tornado out"
SIZES = {"Tornado in": (250, 100), "Tornado out": (150, 70)}   # (core radius, fade-out) of each circle
GAP = 170                        # the red circle circles inside the blue one, this far from its middle
VELOCITY = [0.06, -0.025]        # the storm's old speed and direction
STEPS_PER_TURN = 9000
# name: (strength, drift angle, tint). With COUNTER-clockwise spin a negative drift pulls in and a positive one pushes out (the other way round for clockwise)
SETTINGS = {IN: (0.016, -90, "#1f3352"), OUT: (0.012, -30, "#5a2a30")}  # blue pulls straight in; red is a whirlpool spiralling inwards
# Things get trapped, but not for long: the tornado holds for HOLD_STEPS, then for RELEASE_STEPS
# both circles push outwards (and red spins outwards) to spit everything out, then it grabs again.
HOLD_STEPS, RELEASE_STEPS = 6000, 900
RELEASE = {IN: (0.012, 90), OUT: (0.012, 30)}             # (strength, drift): positive = outward here
TICK_S = 0.5
# Every command shows up as a line in ALIEN's log, so between checks the blue circle's position is
# worked out from its velocity instead of asked for; it is read again every RESYNC_TICKS ticks.
RESYNC_TICKS = 20


def log(msg):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def wrap_delta(d, size):
    return (d + size / 2) % size - size / 2


def setup(alien):
    locs = {l.get("name"): l["location"] for l in alien.call("list_locations")["locations"]}
    ch = []
    for name, (strength, drift, tint) in SETTINGS.items():
        loc = locs[name]
        core, fade = SIZES[name]
        ch += [{"path": "Shape.Shape", "location": loc, "value": "Circular"},
               {"path": "Shape.Shape.Circular.Core radius", "location": loc, "value": core},
               {"path": "Shape.Fade-out radius", "location": loc, "value": fade},
               {"path": "Location.Velocity (x,y)", "location": loc, "value": VELOCITY},
               {"path": "Visualization.Background color", "location": loc, "value": tint, "enabled": True},
               {"path": "Visualization.Show force field", "location": loc, "value": True},
               {"path": "Force field.Field type", "location": loc, "value": "Radial", "enabled": True},
               {"path": "Force field.Field type.Radial.Orientation", "location": loc, "value": "Counter clockwise"},
               {"path": "Force field.Field type.Radial.Strength", "location": loc, "value": strength},
               {"path": "Force field.Field type.Radial.Drift angle", "location": loc, "value": drift}]
    alien.call("set_parameters", {"changes": ch})


def main():
    alien = AlienMCP()
    if len(sys.argv) > 1 and sys.argv[1] == "setup":
        setup(alien)
        print("set up")
        return
    log("started")
    holding = None
    locs, tick = None, 0
    while not os.path.exists(STOP_FILE):
        try:
            step = alien.call("get_statistics", {})["time_step"]
            if locs is None or tick % RESYNC_TICKS == 0:
                fresh = {l.get("name"): l for l in alien.call("list_locations")["locations"]}
                if locs is not None and tick % (RESYNC_TICKS * 30) == 0:   # every few minutes, note how far off the guess was
                    gx = (base[0] + fresh[IN]["velocity"][0] * (step - base_step)) % W
                    gy = (base[1] + fresh[IN]["velocity"][1] * (step - base_step)) % H
                    fx, fy = fresh[IN]["position"]
                    log(f"blue guess off by {math.hypot(wrap_delta(gx - fx, W), wrap_delta(gy - fy, H)):.1f}")
                locs, base, base_step = fresh, fresh[IN]["position"], step
            tick += 1
            a, b = locs[IN], locs[OUT]
            hold = step % (HOLD_STEPS + RELEASE_STEPS) < HOLD_STEPS
            if hold != holding:                        # switch between holding and spitting out
                phase = {n: s[:2] for n, s in SETTINGS.items()} if hold else RELEASE
                ch = []
                for name, (strength, drift) in phase.items():
                    loc = locs[name]["location"]
                    ch += [{"path": "Force field.Field type.Radial.Strength", "location": loc, "value": strength},
                           {"path": "Force field.Field type.Radial.Drift angle", "location": loc, "value": drift}]
                alien.call("set_parameters", {"changes": ch})
                holding = hold
            vx, vy = a["velocity"]                     # the blue circle travels on its own velocity
            ax, ay = base[0] + vx * (step - base_step), base[1] + vy * (step - base_step)
            phi = -2 * math.pi * (step % STEPS_PER_TURN) / STEPS_PER_TURN
            dx, dy = GAP * math.cos(phi), GAP * math.sin(phi)
            alien.call("set_parameters", {"changes": [  # the red one circles inside it
                {"path": "Location.Position (x,y)", "location": b["location"],
                 "value": [round((ax + dx) % W, 1), round((ay + dy) % H, 1)]}]})
        except Exception as e:
            log(f"error: {e!r}; reconnecting")
            locs = None                                # layer numbers may have changed
            time.sleep(3)
            try:
                alien = AlienMCP()
            except Exception as e2:
                log(f"reconnect failed: {e2!r}")
        time.sleep(TICK_S)
    if holding is False:                               # leave it in its normal state
        locs = {l.get("name"): l["location"] for l in alien.call("list_locations")["locations"]}
        alien.call("set_parameters", {"changes": [
            c for name, (strength, drift, _) in SETTINGS.items() for c in (
                {"path": "Force field.Field type.Radial.Strength", "location": locs[name], "value": strength},
                {"path": "Force field.Field type.Radial.Drift angle", "location": locs[name], "value": drift})]})
    os.remove(STOP_FILE)
    log("stop file found, stopped")


if __name__ == "__main__":
    main()
