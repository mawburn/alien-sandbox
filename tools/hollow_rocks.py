"""Hollow out the static rocks so they keep only a thin shell of objects.

Rocks are filled polygons with one object per world unit, so a wall 25 units thick holds 25
objects across. Only the outer few take part in collisions; the rest cost GPU time every step.

  python hollow_rocks.py scan                 scan all solid objects into rocks_scan.json
  python hollow_rocks.py plan [shell=3]       print how many objects would go
  python hollow_rocks.py apply [shell=3] [x1 y1 x2 y2]
                                              delete the interior (optionally only in a box)

The interior is found on a 1-unit occupancy grid: a cell is deleted when every cell within
`shell` units (Chebyshev distance) is also occupied. The deleted cells are merged into
rectangles and removed with select_area + delete_selection.
"""
import json
import os
import sys
import time

from alien_mcp import AlienMCP

HERE = os.path.dirname(os.path.abspath(__file__))
SCAN = os.path.join(HERE, "rocks_scan.json")
MAX = 500


def scan(a):
    info = a.call("get_simulation_info")
    w, h = info["world_width"], info["world_height"]
    objs = {}
    calls = 0

    def tile(cx, cy, s):
        """Square tile of half side s; find_objects searches a circle, so cover the corners."""
        nonlocal calls
        res = a.call("find_objects", {"x": cx, "y": cy, "radius": s * 1.415, "max_results": MAX})
        calls += 1
        if res["found"] >= MAX and s > 1:
            q = s / 2
            for dx in (-q, q):
                for dy in (-q, q):
                    tile(cx + dx, cy + dy, q)
            return
        for o in res["results"]:
            x, y = o["position"]
            if o["kind"] == "solid" and abs(x - cx) <= s and abs(y - cy) <= s:
                objs[o["id"]] = o["position"]

    r = 140
    y = r
    while y - r < h:
        x = r
        while x - r < w:
            tile(x, y, r)
            x += 2 * r
        y += 2 * r
        print(f"  row y={y:.0f}: {len(objs)} solids, {calls} calls", flush=True)
    a.call("clear_selection")
    with open(SCAN, "w") as f:
        json.dump(objs, f)
    print(f"scanned {len(objs)} solid objects in {calls} calls")


def grid_from_scan():
    with open(SCAN) as f:
        objs = json.load(f)
    occ = {}
    for oid, (x, y) in objs.items():
        occ.setdefault((int(x // 1), int(y // 1)), []).append(oid)
    return objs, occ


def interior_cells(occ, shell):
    cells = set(occ)
    inner = set()
    for (cx, cy) in cells:
        if all((cx + dx, cy + dy) in cells
               for dx in range(-shell, shell + 1) for dy in range(-shell, shell + 1)):
            inner.add((cx, cy))
    return inner


def rectangles(inner):
    """Merge cells into rectangles: horizontal runs per row, then stack equal runs downwards."""
    runs = {}
    rows = {}
    for x, y in inner:
        rows.setdefault(y, []).append(x)
    for y, xs in rows.items():
        xs.sort()
        start = prev = xs[0]
        for x in xs[1:] + [None]:
            if x is not None and x == prev + 1:
                prev = x
                continue
            runs[(start, prev, y)] = True
            if x is not None:
                start = prev = x
    rects = []
    used = set()
    for (x0, x1, y) in sorted(runs, key=lambda r: (r[2], r[0])):
        if (x0, x1, y) in used:
            continue
        y1 = y
        while (x0, x1, y1 + 1) in runs and (x0, x1, y1 + 1) not in used:
            y1 += 1
            used.add((x0, x1, y1))
        used.add((x0, x1, y))
        rects.append((x0, y, x1, y1))
    return rects


def in_box(cell, box):
    return box is None or (box[0] <= cell[0] <= box[2] and box[1] <= cell[1] <= box[3])


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    a = AlienMCP()
    if cmd == "scan":
        scan(a)
        return
    shell = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    box = tuple(float(v) for v in sys.argv[3:7]) if len(sys.argv) >= 7 else None
    objs, occ = grid_from_scan()
    inner = {c for c in interior_cells(occ, shell) if in_box(c, box)}
    n_del = sum(len(occ[c]) for c in inner)
    rects = rectangles(inner)
    print(f"{len(objs)} solids, {n_del} interior objects ({100 * n_del / len(objs):.0f}%), "
          f"{len(rects)} rectangles, shell {shell}")
    if cmd != "apply":
        return
    t0 = time.time()
    deleted = 0
    for i, (x0, y0, x1, y1) in enumerate(rects):
        # cell (x, y) holds positions in [x, x+1); stay just inside the outer edge
        sel = a.call("select_area", {"x1": x0 + 0.001, "y1": y0 + 0.001,
                                     "x2": x1 + 0.999, "y2": y1 + 0.999})
        a.call("delete_selection")
        deleted += 1
        if i % 500 == 0:
            print(f"  {i}/{len(rects)} rectangles, {time.time() - t0:.0f}s", flush=True)
    a.call("clear_selection")
    print(f"deleted {len(rects)} rectangles in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
