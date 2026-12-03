"""Streams of the Stone Pond world: three long winding streams across the whole map that
together make one loose S-shaped current, but don't run directly into each other.

- Top stream: from the west edge along the top, eastwards, ending north of the North source.
- Middle stream: from the east side westwards, through the lower passage of the dividing
  wall, ending south-east of the West source, heading south-west.
- Bottom stream: along the bottom, eastwards, ending in the south-east heading north-east.
Each end points into open water, not at the start of the next stream, so things drift
loosely from one stream to the next.

Each stream is a chain of circular linear-force layers; each pushes along the chain.
ALIEN angles: 0 points up, 90 right, 180 down, -90 left.

Usage: python streams.py plan     print the layers
       python streams.py apply    replace all stream layers with these
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP

STRENGTH = 0.0002
CORE, FADE = 380, 280
SPACING, PER_STREAM = 850, 5   # circles this far apart along the path, so the chain looks connected
TINT = "#17273a"            # the same faint blue the streams had before
SOURCES = [(1294, 2675), (4340, 983)]
# name, path (in flow order), angle of the last piece; the circles are placed along the path
STREAMS = [
    # kept ~700 below the top edge: closer, the circles spill over and show up at the bottom
    ("Top stream",    [(350, 1350), (1350, 1050), (2400, 720), (3500, 700), (4550, 700)], 95),
    ("Middle stream", [(6100, 2000), (5150, 2150), (4100, 2450), (3073, 2572), (2050, 3050)], -125),
    ("Bottom stream", [(1300, 4300), (1800, 4200), (2950, 4100), (4100, 4200), (5250, 4050)], 70),
]
OLD = (" stream", " gyre ", "River ", "Corner ", "Whirl ")
# circles the user had removed to free layer slots for the tornado jets
DROP = {"Top stream 1", "Middle stream 4", "Middle stream 5"}   # Middle 4 removed by the user 2026-12-03
# circles placed by hand: name -> (position, angle). The user wanted the bottom stream's right end
# raised up and tilted down-left, feeding into the stream like a side stream.
OVERRIDE = {"Bottom stream 5": ((4450, 3500), -138)}


def heading(a, b):
    return math.degrees(math.atan2(b[0] - a[0], -(b[1] - a[1])))


def along(path):
    """PER_STREAM points SPACING apart along the path."""
    out, want, walked = [], 0.0, 0.0
    for (ax, ay), (bx, by) in zip(path, path[1:]):
        seg = math.hypot(bx - ax, by - ay)
        while want <= walked + seg and len(out) < PER_STREAM:
            t = (want - walked) / seg
            out.append((round(ax + t * (bx - ax)), round(ay + t * (by - ay))))
            want += SPACING
        walked += seg
    return out


def layers():
    out = []
    for name, path, last in STREAMS:
        pts = along(path)
        for i, p in enumerate(pts):
            if i == len(pts) - 1:
                angle = last
            elif i == 0:
                angle = heading(p, pts[1])
            else:                                       # halfway between the way in and the way out
                a, b = heading(pts[i - 1], p), heading(p, pts[i + 1])
                angle = a + ((b - a + 180) % 360 - 180) / 2
            n = f"{name} {i + 1}"
            if n in OVERRIDE:
                p, angle = OVERRIDE[n]
            if n not in DROP:
                out.append((n, p, round((angle + 180) % 360 - 180)))
    return out


def main():
    ls = layers()
    for name, (x, y), a in ls:
        src = min(math.hypot(x - sx, y - sy) for sx, sy in SOURCES)
        print(f"{name:16s} ({x:5d},{y:5d}) angle {a:4d}  nearest source {src:5.0f}")
    if len(sys.argv) < 2 or sys.argv[1] != "apply":
        return
    alien = AlienMCP()
    locs = alien.call("list_locations")["locations"]
    old = [l["location"] for l in locs if l["type"] == "layer" and any(k in l.get("name", "") for k in OLD)]
    for loc in sorted(old, reverse=True):
        alien.call("delete_location", {"location": loc})
    weather = next(l["location"] for l in alien.call("list_locations")["locations"] if l.get("name") == "Weather")
    for i, (name, pos, angle) in enumerate(ls):
        loc = weather + 1 + i
        alien.call("add_layer", {"after_location": loc - 1})
        ch = [{"path": "General.Layer name", "value": name},
              {"path": "Location.Position (x,y)", "value": list(pos)},
              {"path": "Location.Velocity (x,y)", "value": [0, 0]},
              {"path": "Shape.Shape", "value": "Circular"},
              {"path": "Shape.Shape.Circular.Core radius", "value": CORE},
              {"path": "Shape.Fade-out radius", "value": FADE},
              {"path": "Visualization.Background color", "value": TINT, "enabled": True},
              {"path": "Visualization.Show force field", "value": True},
              {"path": "Force field.Field type", "value": "Linear", "enabled": True},
              {"path": "Force field.Field type.Linear.Angle", "value": angle},
              {"path": "Force field.Field type.Linear.Strength", "value": STRENGTH}]
        alien.call("set_parameters", {"changes": [dict(x, location=loc) for x in ch]})
    print("applied")


if __name__ == "__main__":
    main()
