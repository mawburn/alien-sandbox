"""Run the Drifting Curl Pond's recurring particle drop through ALIEN MCP."""

from math import hypot
import msvcrt
from pathlib import Path
from tempfile import gettempdir
import time

from scene import ROOT, connect, load_profile, source_locations, world_size


STOP_FILE = ROOT / "snapshots" / "drifting-curl-pond.stop"
LOCK_FILE = Path(gettempdir()) / "alien-drifting-curl-pulse-8765.lock"


def clear_particle_selection(alien):
    selection = alien.call("get_simulation_info")["selection"]
    if not selection["objects"] and selection["energy_particles"] == 1:
        alien.call("clear_selection")


def release(alien, center, pulse):
    center_x, center_y = center
    count = 0
    try:
        for dx, dy, vx, vy in pulse["points"]:
            alien.call("create_object", {
                "material": "energy_particle",
                "x": center_x + dx,
                "y": center_y + dy,
                "energy": pulse["particle_energy"],
                "color": pulse["color"],
            })
            selection = alien.call("get_simulation_info")["selection"]
            if selection["objects"] or selection["energy_particles"] != 1:
                break
            try:
                alien.call("set_selection_velocity", {"vx": vx, "vy": vy})
            except RuntimeError as exc:
                if "Nothing is selected" not in str(exc):
                    raise
                break
            count += 1
        return count
    finally:
        clear_particle_selection(alien)


def run(alien, profile):
    pulse = profile["pulse"]
    last_step = next_release = -1
    max_speed = max(hypot(vx, vy) for _, _, vx, vy in pulse["points"])
    print(f"Watching {pulse['marker']}; maximum launch speed {max_speed:.3f} per step.", flush=True)
    while not STOP_FILE.exists():
        scene = alien.call("get_simulation_info")
        step = scene["time_step"]
        marker = next((location for location in source_locations(alien)
                       if location["name"] == pulse["marker"]), None)
        if world_size(scene) != profile["world_size"] or marker is None or step < last_step:
            print("The scene changed or was rewound. Pulse driver stopped.", flush=True)
            return
        last_step = step
        selection = scene["selection"]
        if (scene["running"] and step >= next_release
                and not selection["objects"] and not selection["energy_particles"]):
            count = release(alien, marker["position"], pulse)
            print(f"Step {step}: launched {count}/{len(pulse['points'])} particles "
                  f"at {pulse['particle_energy']} energy each.", flush=True)
            next_release = step + pulse["period_steps"]
        time.sleep(1)
    print(f"Stop file found: {STOP_FILE}", flush=True)


if __name__ == "__main__":
    with LOCK_FILE.open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit("A Drifting Curl Pond pulse driver is already running.")
        try:
            run(connect(), load_profile())
        except (OSError, RuntimeError, ValueError) as exc:
            raise SystemExit(f"Pulse driver stopped: {exc}") from exc
