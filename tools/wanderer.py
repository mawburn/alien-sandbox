"""Runs the moving and random parts of the Stone Pond world, quietly.

- Wandering Drifter: about every half hour (25-35 min, random) the 'Drifter' source turns onto a
  new random heading at the same speed, so it doesn't retrace the same straight lines on the
  wrapping map. 'Drifter push' gets the same velocity and is put back on top of the Drifter.
- Flickering spring: the 'Spring' source in the bottom-right switches on and off at random
  (each spell SPRING_MIN_S..SPRING_MAX_S long). Off = the 'Spring switch' layer disables it (its
  energy stays in the external pool) and its light goes dark. Stopping the script leaves it on.

ALIEN lists every command it receives (log and console mode), so this sends almost nothing:
one list_locations and one set_parameters when something changes, no calls in between.
- Bouncing Pebble (pebble.py): the small 'Pebble' source bounces off rocks; its 'Pebble push'
  layer goes with it, spinning and breathing (6 s drawing in, 3 s spitting out). A few get_time_info calls between bounces, timed by the distance to the next rock.
The Drifter does not bounce (that was world_driver.py; don't run both). The tornado was removed 2026-12-02.

Usage: python wanderer.py        stop: create 'wanderer.stop' next to this script
"""
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP
from drifter import Rocks
from pebble import Pebble

HERE = os.path.dirname(os.path.abspath(__file__))
STOP_FILE = os.path.join(HERE, "wanderer.stop")
LOG_FILE = os.path.join(HERE, "wanderer.log")

MIN_WAIT_S, MAX_WAIT_S = 1500, 2100      # time between turns of the Drifter (~30 min)
MIN_TURN_DEG = 45                         # every turn changes the heading by at least this much
DRIFTER, PUSH = "Drifter", "Drifter push"

SPRING, SWITCH = "Spring", "Spring switch"
SPRING_MIN_S, SPRING_MAX_S = 300, 1800    # each on or off spell lasts 5-30 min
SPRING_LIGHT = 0.2

POLL_S = 5                                # only checks the stop file and the clock


def log(msg):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def locations(alien):
    return {l.get("name"): l for l in alien.call("list_locations")["locations"]}


def new_velocity(v):
    speed = math.hypot(*v)
    heading = math.atan2(v[1], v[0])
    turn = math.radians(random.uniform(MIN_TURN_DEG, 180)) * random.choice((-1, 1))
    h = heading + turn
    return [round(speed * math.cos(h), 5), round(speed * math.sin(h), 5)], math.degrees(turn)


def drifter_changes(locs):
    lead = locs[DRIFTER]
    v, deg = new_velocity(lead["velocity"])
    changes = [{"path": "Location.Velocity (x,y)", "location": lead["location"], "value": v}]
    if PUSH in locs:
        changes += [{"path": "Location.Velocity (x,y)", "location": locs[PUSH]["location"], "value": v},
                    {"path": "Location.Position (x,y)", "location": locs[PUSH]["location"], "value": lead["position"]}]
    x, y = lead["position"]
    log(f"drifter near ({x:.0f}, {y:.0f}) turned {deg:+.0f} deg -> velocity {v}")
    return changes


def spring_changes(locs, on):
    if SPRING not in locs or SWITCH not in locs:
        return []
    log(f"spring {'ON' if on else 'OFF'}")
    return [{"path": "Radiation.Disable radiation sources", "location": locs[SWITCH]["location"], "value": not on},
            {"path": "Visualization.Light brightness", "location": locs[SPRING]["location"],
             "value": SPRING_LIGHT if on else 0}]


def main():
    alien = AlienMCP()
    log("started")
    pebble = Pebble(Rocks(), log)
    pebble_due = 0.0
    alien.call("set_parameters", {"changes": spring_changes(locations(alien), True)})
    turn_due = time.time() + random.uniform(MIN_WAIT_S, MAX_WAIT_S)
    spring_on, spring_due = True, time.time() + random.uniform(SPRING_MIN_S, SPRING_MAX_S)
    while not os.path.exists(STOP_FILE):
        now = time.time()
        if now >= turn_due or now >= spring_due:
            try:
                locs = locations(alien)
                changes = []
                if now >= turn_due:
                    changes += drifter_changes(locs)
                    turn_due = now + random.uniform(MIN_WAIT_S, MAX_WAIT_S)
                if now >= spring_due:
                    spring_on = not spring_on
                    changes += spring_changes(locs, spring_on)
                    spring_due = now + random.uniform(SPRING_MIN_S, SPRING_MAX_S)
                if changes:
                    alien.call("set_parameters", {"changes": changes})
            except Exception as e:
                log(f"error: {e!r}; retry in 60 s")
                if now >= turn_due:
                    turn_due = now + 60
                if now >= spring_due:
                    spring_due = now + 60
                try:
                    alien = AlienMCP()
                except Exception as e2:
                    log(f"reconnect failed: {e2!r}")
        if now >= pebble_due:
            try:
                pebble_due = pebble.tick(alien, now)
            except Exception as e:
                log(f"pebble error: {e!r}; retry in 30 s")
                pebble.target, pebble.due = None, now + 30
                pebble_due = now + 30
                try:
                    alien = AlienMCP()
                except Exception as e2:
                    log(f"reconnect failed: {e2!r}")
        time.sleep(max(0.2, min(POLL_S, pebble_due - time.time())))
    try:
        pebble.breathe(alien, time.time(), inhale=True)                                    # leave it inhaling
    except Exception as e:
        log(f"could not reset the pebble breathing: {e!r}")
    try:
        alien.call("set_parameters", {"changes": spring_changes(locations(alien), True)})   # leave the spring on
    except Exception as e:
        log(f"could not switch the spring back on: {e!r}")
    os.remove(STOP_FILE)
    log("stop file found, stopped")


if __name__ == "__main__":
    main()
