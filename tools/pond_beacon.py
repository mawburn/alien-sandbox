"""Turns the beam of the pond beacon like a lighthouse. The beam is a row of small
radiation sources ('Beam 1' .. 'Beam N') reaching out from the pond centre; this script
keeps moving them around the centre and points their energy outwards along the beam.
The angle follows the simulation's time step, so the beam stands still while paused.

Runs until the file 'beacon.stop' appears next to this script.

Usage: python pond_beacon.py
"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP

HERE = os.path.dirname(os.path.abspath(__file__))
STOP_FILE = os.path.join(HERE, "beacon.stop")
LOG_FILE = os.path.join(HERE, "pond_beacon.log")

CENTRE = (3400.0, 2640.0)
RADII = [150, 320, 490, 660, 830]     # distance of 'Beam 1' .. 'Beam 5' from the centre
DEG_PER_STEP = 0.05                   # one turn every 7200 time steps, clockwise
TICK_S = 0.25                         # real seconds between updates


def log(msg):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def beam_locations(alien):
    names = {loc.get("name"): loc["location"] for loc in alien.call("list_locations")["locations"]}
    return [names[f"Beam {i + 1}"] for i in range(len(RADII))]


def update(alien, moving=True):
    step = alien.call("get_time_info")["time_step"]
    theta = math.radians(step * DEG_PER_STEP % 360)
    dx, dy = math.cos(theta), math.sin(theta)
    omega = math.radians(DEG_PER_STEP) if moving else 0.0
    jet = round(math.degrees(math.atan2(dx, -dy)), 1)      # ALIEN: 0 = up, 90 = right
    changes = []
    for loc, r in zip(beam_locations(alien), RADII):
        changes += [
            {"path": "Location.Position (x,y)", "location": loc,
             "value": [round(CENTRE[0] + r * dx, 1), round(CENTRE[1] + r * dy, 1)]},
            {"path": "Location.Velocity (x,y)", "location": loc,
             "value": [round(-omega * r * dy, 4), round(omega * r * dx, 4)]},
            {"path": "Radiation.Radiation angle", "location": loc, "value": jet, "enabled": True},
        ]
    alien.call("set_parameters", {"changes": changes})


def main():
    alien = AlienMCP()
    update(alien)
    log("beacon started")
    while not os.path.exists(STOP_FILE):
        try:
            update(alien)
        except Exception as e:
            log(f"error: {e!r}; reconnecting")
            time.sleep(3)
            try:
                alien = AlienMCP()
            except Exception as e2:
                log(f"reconnect failed: {e2!r}")
        time.sleep(TICK_S)
    try:
        update(alien, moving=False)
        log("stop file found, beam parked")
    finally:
        os.remove(STOP_FILE)


if __name__ == "__main__":
    main()
