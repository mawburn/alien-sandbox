"""Makes the Stone Pond storm breathe: it sucks everything into its middle for a while,
then blasts it all back out, and repeats. A fixed suck-in plus push-out would trap things
in a ring where the two balance; switching between the two leaves no such trap.

Works on the layers 'Storm' (outer part) and 'Storm eye' (middle), which travel together.
Timing is counted in simulation steps, so it keeps pace whatever the speed.
Runs until the file 'storm_pulse.stop' appears next to this script.

Usage: python storm_pulse.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP

HERE = os.path.dirname(os.path.abspath(__file__))
STOP_FILE = os.path.join(HERE, "storm_pulse.stop")
LOG_FILE = os.path.join(HERE, "storm_pulse.log")

SUCK_STEPS, BLAST_STEPS = 4000, 1500
# (strength, drift angle) of the outer part and the eye; drift > 0 pulls in, < 0 pushes out
SUCK = {"Storm": (0.006, 70), "Storm eye": (0.006, 70)}
BLAST = {"Storm": (0.006, -70), "Storm eye": (0.015, -80)}


def log(msg):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def apply(alien, phase):
    locs = {l.get("name"): l["location"] for l in alien.call("list_locations")["locations"]}
    changes = []
    for name, (strength, drift) in phase.items():
        changes += [{"path": "Force field.Field type.Radial.Strength", "location": locs[name], "value": strength},
                    {"path": "Force field.Field type.Radial.Drift angle", "location": locs[name], "value": drift}]
    alien.call("set_parameters", {"changes": changes})


def main():
    alien = AlienMCP()
    log("started")
    phase, name, until = SUCK, "suck", 0
    while not os.path.exists(STOP_FILE):
        try:
            step = alien.call("get_statistics", {})["time_step"]
            if step >= until:
                apply(alien, phase)
                until = step + (SUCK_STEPS if phase is SUCK else BLAST_STEPS)
                phase, name = (BLAST, "blast") if phase is SUCK else (SUCK, "suck")
        except Exception as e:
            log(f"error: {e!r}; reconnecting")
            time.sleep(3)
            try:
                alien = AlienMCP()
            except Exception as e2:
                log(f"reconnect failed: {e2!r}")
        time.sleep(0.25)
    apply(alien, SUCK)
    os.remove(STOP_FILE)
    log("stop file found, stopped")


if __name__ == "__main__":
    main()
