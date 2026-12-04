"""Inspect or apply the tracked Drifting Curl Pond settings through ALIEN MCP."""

import argparse
import json
from math import isclose
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from alien_mcp import AlienMCP, URL


def load_profile():
    with (HERE / "scene.json").open(encoding="utf-8") as profile_file:
        profile = json.load(profile_file)
    names = [source["name"] for source in profile["sources"]]
    if len(names) != len(set(names)) or profile["pulse"]["marker"] not in names:
        raise ValueError("Source names must be unique and include the pulse marker.")
    if sum(source["relative_strength"] for source in profile["sources"]) > 1:
        raise ValueError("Source strengths must add up to at most 1.")
    pulse = profile["pulse"]
    if pulse["period_steps"] <= 0 or pulse["particle_energy"] <= 0 or not pulse["points"]:
        raise ValueError("A pulse needs a positive period, positive energy, and at least one point.")
    return profile


def connect():
    host = urlsplit(URL).hostname
    existing = os.environ.get("NO_PROXY", "")
    os.environ["NO_PROXY"] = ",".join(part for part in (existing, host) if part)
    return AlienMCP()


def world_size(scene):
    return [scene["world_width"], scene["world_height"]]


def source_locations(alien):
    return [location for location in alien.call("list_locations")["locations"]
            if location["type"] == "radiation_source"]


def source_changes(source, location):
    values = {
        "Location.Position (x,y)": source["position"],
        "Location.Velocity (x,y)": [0, 0],
        "Visualization.Light color": source["light_color"],
        "Visualization.Light brightness": source["light_brightness"],
        "Visualization.Light range": source["light_range"],
        "Visualization.Show radiation center": source["show_center"],
    }
    if source["shape"] == "Circular":
        values["Shape.Shape.Circular.Radius"] = source["radius"]
    else:
        values["Shape.Shape.Rectangular.Size (width, height)"] = source["size"]
    return [
        {"location": location, "path": path, "value": value}
        for path, value in values.items()
    ] + [{
        "location": location,
        "path": "Radiation.Radiation angle",
        "enabled": source["angle"] is not None,
        "value": source["angle"] or 0,
    }]


def apply(alien, profile, refill):
    scene = alien.call("get_simulation_info")
    if world_size(scene) != profile["world_size"] or scene["running"]:
        raise ValueError("Apply requires a paused world with the dimensions in scene.json.")

    desired_names = {source["name"] for source in profile["sources"]}
    existing = source_locations(alien)
    existing_names = {location["name"] for location in existing}
    if existing_names - desired_names or len(existing_names) != len(existing):
        raise ValueError("Use a new world or one containing only uniquely named pond sources.")

    for source in profile["sources"]:
        if source["name"] in existing_names:
            continue
        before = {location["location"] for location in source_locations(alien)}
        alien.call("add_radiation_source")
        after = {location["location"] for location in source_locations(alien)}
        location, = after - before
        alien.call("set_parameters", {"changes": [{
            "location": location, "path": "General.Source name", "value": source["name"],
        }]})

    locations = {item["name"]: item["location"] for item in source_locations(alien)}
    base = dict(profile["base"])
    if refill:
        base["Guided energy supply.External energy amount"] = profile["start_energy"]
    changes = [{"path": path, "value": value} for path, value in base.items()]
    for source in profile["sources"]:
        location = locations[source["name"]]
        alien.call("set_parameters", {"changes": [{
            "location": location, "path": "Shape.Shape", "value": source["shape"],
        }]})
        changes.extend(source_changes(source, location))
    alien.call("set_parameters", {"changes": changes})

    # Reset and pin the controlled strengths before applying the final shares.
    # This also permits reruns when one source's share moves from another source.
    for factor in (0, 1):
        for source in profile["sources"]:
            alien.call("set_parameters", {"changes": [{
                "location": locations[source["name"]],
                "path": "General.Relative strength",
                "value": source["relative_strength"] * factor,
                "pinned": True,
            }]})


def equal_setting(actual, expected):
    if isinstance(expected, bool):
        return actual is expected
    if isinstance(expected, (int, float)):
        return isinstance(actual, (int, float)) and isclose(actual, expected, abs_tol=1e-6)
    if isinstance(expected, list):
        return (isinstance(actual, list) and len(actual) == len(expected)
                and all(equal_setting(a, e) for a, e in zip(actual, expected)))
    return actual == expected


def check(alien, profile):
    scene = alien.call("get_simulation_info")
    if world_size(scene) != profile["world_size"]:
        raise ValueError(f"Loaded world has dimensions {world_size(scene)}.")
    locations = {item["name"]: item for item in source_locations(alien)}
    problems = []
    for source in profile["sources"]:
        name = source["name"]
        marker = locations.get(name)
        if marker is None:
            problems.append(f"Missing source: {name}")
            continue
        location = marker["location"]
        expected = source_changes(source, location)
        expected.extend([
            {"path": "Shape.Shape", "value": source["shape"]},
            {"path": "General.Relative strength", "value": source["relative_strength"],
             "pinned": True},
        ])
        groups = sorted({change["path"].split(".", 1)[0] for change in expected})
        actual = {}
        for group in groups:
            result = alien.call("get_parameters", {"group": group, "location": location})
            actual.update({parameter["path"]: parameter for parameter in result["parameters"]})
        for change in expected:
            path = change["path"]
            fields = ["value"] if change.get("enabled", True) else []
            fields.extend(field for field in ("enabled", "pinned") if field in change)
            if any(not equal_setting(actual.get(path, {}).get(field), change[field])
                   for field in fields):
                problems.append(f"{name}: {path} differs from scene.json")
    groups = sorted({path.split(".", 1)[0] for path in profile["base"]})
    for group in groups:
        result = alien.call("get_parameters", {"group": group})
        for parameter in result["parameters"]:
            path = parameter["path"]
            if path not in profile["base"]:
                continue
            expected = profile["base"][path]
            actual = parameter["value"]
            if parameter.get("colors") == "per_color" and not isinstance(expected, list):
                expected = [expected] * len(actual)
            if not equal_setting(actual, expected):
                problems.append(f"Base: {path} differs from scene.json")
    return problems, scene["time_step"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Apply the local profile to a paused scene.")
    parser.add_argument("--refill", action="store_true", help="Reset the pool to start_energy with --apply.")
    args = parser.parse_args()
    if args.refill and not args.apply:
        parser.error("--refill requires --apply")
    try:
        profile = load_profile()
        alien = connect()
        if args.apply:
            apply(alien, profile, args.refill)
        problems, step = check(alien, profile)
        if problems:
            raise ValueError("\n".join(problems))
        print(f"Drifting Curl Pond sources match scene.json at step {step}.")
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
