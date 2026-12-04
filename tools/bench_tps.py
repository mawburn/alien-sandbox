"""Measure ALIEN's average simulation speed over a time window.

The instant `tps` from get_time_info swings a lot, so this samples the time step at the start
and end of a window and divides by the wall-clock time between them.

Usage: python bench_tps.py [seconds=15] [label]
"""
import sys
import time

from alien_mcp import AlienMCP


def measure(a, seconds=15.0, warmup=3.0):
    a.call("set_speed_limit")                     # no limit, the GUI may have set one
    if not a.call("get_time_info")["running"]:
        a.call("run_simulation")
    time.sleep(warmup)
    s0, t0 = a.call("get_time_info")["time_step"], time.perf_counter()
    time.sleep(seconds)
    s1, t1 = a.call("get_time_info")["time_step"], time.perf_counter()
    tps = (s1 - s0) / (t1 - t0)
    return tps, 1000.0 / tps if tps else float("inf")


if __name__ == "__main__":
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 15.0
    label = sys.argv[2] if len(sys.argv) > 2 else ""
    a = AlienMCP()
    st = a.call("get_statistics", {"max_lineages": 0})
    tps, ms = measure(a, secs)
    print(f"{label:24s} {tps:8.1f} TPS  {ms:6.3f} ms/step  "
          f"solids={st['solid_objects']} cells={st['cells']} particles={st['energy_particles']}")
