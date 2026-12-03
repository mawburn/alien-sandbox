"""Makes the 'Comet' radiation source circle the hub rock erratically: its orbit
speeds up, slows down, sometimes reverses, and wanders in and out. The jet spins.
Runs until the file 'comet.stop' appears next to this script, then parks the comet
at the hub.

Usage: python comet_driver.py
"""
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP

HERE = os.path.dirname(os.path.abspath(__file__))
STOP_FILE = os.path.join(HERE, "comet.stop")
LOG_FILE = os.path.join(HERE, "comet_driver.log")

HUB = (3400.0, 2500.0)
R_MIN, R_MAX = 170.0, 380.0   # orbit stays outside the rock (radius 110)
TICK_S = 0.5                  # real seconds between updates
OMEGA_MAX = 0.17              # radians per tick, about a lap every 18 s at full speed
OMEGA_MIN = 0.02
OMEGA_JITTER = 0.03
REVERSE_CHANCE = 0.01         # per tick
R_JITTER = 13.0
SPIN_DEG = 12.0               # jet rotation per tick
MAX_V = 3.5                   # ALIEN caps source velocity at 4


def log(msg):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def find_comet(alien):
    for loc in alien.call("list_locations")["locations"]:
        if loc.get("name") == "Comet":
            return loc
    raise RuntimeError("no radiation source named 'Comet'")


def main():
    random.seed()
    alien = AlienMCP()
    idx = find_comet(alien)["location"]
    theta, radius = random.uniform(-math.pi, math.pi), (R_MIN + R_MAX) / 2
    omega = 0.08
    jet = 0.0
    last_step = alien.call("get_time_info")["time_step"]
    steps_per_tick = 100.0
    alien.call("set_parameters", {"changes": [
        {"path": "Location.Position (x,y)", "location": idx,
         "value": [HUB[0] + radius * math.cos(theta), HUB[1] + radius * math.sin(theta)]},
        {"path": "Radiation.Radiation angle", "location": idx, "value": 0, "enabled": True}]})
    log(f"orbit mode started, comet at location {idx}")

    while not os.path.exists(STOP_FILE):
        try:
            step = alien.call("get_time_info")["time_step"]
            if step > last_step:
                steps_per_tick = 0.7 * steps_per_tick + 0.3 * (step - last_step)
            last_step = step

            omega += random.gauss(0, OMEGA_JITTER)
            if random.random() < REVERSE_CHANCE:
                omega = -omega
            omega = max(-OMEGA_MAX, min(OMEGA_MAX, omega))
            if abs(omega) < OMEGA_MIN:
                omega = math.copysign(OMEGA_MIN, omega or 1)
            theta += omega
            radius += random.gauss(0, R_JITTER)
            radius = max(R_MIN, min(R_MAX, radius))
            tx, ty = HUB[0] + radius * math.cos(theta), HUB[1] + radius * math.sin(theta)

            comet = find_comet(alien)
            idx = comet["location"]
            x, y = comet["position"]
            vx, vy = (tx - x) / steps_per_tick, (ty - y) / steps_per_tick
            speed = math.hypot(vx, vy)
            if speed > MAX_V:
                vx, vy = vx * MAX_V / speed, vy * MAX_V / speed
            changes = [
                {"path": "Location.Velocity (x,y)", "location": idx, "value": [round(vx, 4), round(vy, 4)]},
                {"path": "Radiation.Radiation angle", "location": idx,
                 "value": round((jet := (jet + SPIN_DEG + 180) % 360 - 180), 1), "enabled": True},
            ]
            if math.hypot(x - HUB[0], y - HUB[1]) > R_MAX + 300:   # drifted off (e.g. paused, lag): snap back
                changes.append({"path": "Location.Position (x,y)", "location": idx, "value": [round(tx, 1), round(ty, 1)]})
            alien.call("set_parameters", {"changes": changes})
        except Exception as e:
            log(f"error: {e!r}; reconnecting")
            time.sleep(3)
            try:
                alien = AlienMCP()
            except Exception as e2:
                log(f"reconnect failed: {e2!r}")
        time.sleep(TICK_S)

    try:
        idx = find_comet(alien)["location"]
        alien.call("set_parameters", {"changes": [
            {"path": "Location.Velocity (x,y)", "location": idx, "value": [0, 0]},
            {"path": "Location.Position (x,y)", "location": idx, "value": list(HUB)},
            {"path": "Radiation.Radiation angle", "location": idx, "enabled": False},
        ]})
        log("stop file found, comet parked at hub")
    finally:
        os.remove(STOP_FILE)


if __name__ == "__main__":
    main()
