"""Bring the stream layers in line with streams.py without deleting anything else:
moves/turns circles that exist, adds missing ones right after the previous circle of their stream.

Usage: python streams_sync.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alien_mcp import AlienMCP
import streams as S


def props(name, pos, angle):
    return [{"path": "General.Layer name", "value": name},
            {"path": "Location.Position (x,y)", "value": list(pos)},
            {"path": "Location.Velocity (x,y)", "value": [0, 0]},
            {"path": "Shape.Shape", "value": "Circular"},
            {"path": "Shape.Shape.Circular.Core radius", "value": S.CORE},
            {"path": "Shape.Fade-out radius", "value": S.FADE},
            {"path": "Visualization.Background color", "value": S.TINT, "enabled": True},
            {"path": "Visualization.Show force field", "value": True},
            {"path": "Force field.Field type", "value": "Linear", "enabled": True},
            {"path": "Force field.Field type.Linear.Angle", "value": angle},
            {"path": "Force field.Field type.Linear.Strength", "value": S.STRENGTH}]


def main():
    alien = AlienMCP()
    prev = None
    for name, pos, angle in S.layers():
        locs = {l.get("name"): l["location"] for l in alien.call("list_locations")["locations"] if l["type"] == "layer"}
        if name in locs:
            loc = locs[name]
            alien.call("set_parameters", {"changes": [
                {"path": "Location.Position (x,y)", "location": loc, "value": list(pos)},
                {"path": "Force field.Field type.Linear.Angle", "location": loc, "value": angle}]})
            print("moved", name, pos, angle)
        else:
            after = locs[prev]
            alien.call("add_layer", {"after_location": after})
            alien.call("set_parameters", {"changes": [dict(c, location=after + 1) for c in props(name, pos, angle)]})
            print("added", name, pos, angle)
        prev = name


if __name__ == "__main__":
    main()
