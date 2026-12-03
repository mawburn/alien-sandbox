"""Energy held by plants and by animals, from a scan of every cell in the world.

find_objects returns each cell's usable energy, its creature and its cell type. The world is covered in
squares (each searched with a circle that reaches its corners); a square with more than 500 objects (the cap of one search) is split into four, down to a
radius of 6, so even the densest spots are counted. A creature with an attacker cell is an animal,
anything else a plant.

Animal families: every sensor cell of every animal (plus one cell of each animal without a sensor) is
inspected, which gives the creature's lineage and what its sensors hunt for. Colour 7 (plants) only means
herbivore, other colours only carnivore, both omnivore, none eyeless. Each family gets its creatures,
energy and diet mix. About 3,000-4,000 find requests and a few hundred inspects short requests per scan, so it runs every few minutes only.
find_objects replaces ALIEN's selection, so the scan clears it when done.
"""
import json
import os
import statistics as st
import time

WORLD_W, WORLD_H = 6800, 5280
PLANT_BIT = 128
ALL_COLORS = 1023
BIN, BINS = 10, 26                      # energy per cell histogram: 0-10, 10-20, ... 250+


def collect(alien):
    """Every cell (id -> creature, type, energy), plus for animals their lineage and the colours their
    sensors hunt for. Animals are looked up right after their square is searched: most are gone a minute
    later, so a lookup at the end of the scan would miss them."""
    cells, lineage, seen, done = {}, {}, {}, set()

    def lookup(results):
        by_cr = {}
        for o in results:
            if o.get("kind") == "cell" and o.get("creature_id"):
                by_cr.setdefault(o["creature_id"], []).append(o)
        ids = []
        for cr, group in by_cr.items():
            if cr in done:
                continue
            types = [o.get("cell_type") for o in group]
            if "sensor" in types:
                ids += [o["id"] for o in group if o.get("cell_type") == "sensor"]
            elif "attacker" in types:
                ids.append(group[0]["id"])
            else:
                continue
            done.add(cr)
        for i in range(0, len(ids), 20):
            res = alien.call("inspect_objects", {"ids": ids[i:i + 20]})
            for o in res.get("objects", []):
                c = o.get("creature") or {}
                cr = c.get("id")
                if cr is None:
                    continue
                lineage[cr] = c.get("lineageId")
                ct = ((o["object"].get("type") or {}).get("cell") or {}).get("cellType") or {}
                det = ((ct.get("sensor") or {}).get("mode") or {}).get("detectCreature")
                if det is not None:
                    seen[cr] = seen.get(cr, 0) | det.get("restrictToColors", ALL_COLORS)

    def cover(x, y, r):
        # the search is a circle, so it reaches the square's corners: radius = half side * sqrt(2)
        res = alien.call("find_objects", {"x": x, "y": y, "radius": r * 1.415, "max_results": 500})
        if res.get("found", 0) > 500 and r > 6:
            h = r / 2
            for dx in (-h, h):
                for dy in (-h, h):
                    cover(x + dx, y + dy, h)
            return
        results = res.get("results", [])
        for o in results:
            if o.get("kind") == "cell":
                cells[o["id"]] = (o.get("creature_id"), o.get("cell_type"), o.get("energy") or 0.0)
        lookup(results)

    for y in range(50, WORLD_H + 50, 100):
        for x in range(50, WORLD_W + 50, 100):
            cover(x, y, 50)
    return cells, lineage, seen


def families(creatures, lineage, seen, names):
    """Animals summed per family, with their diet."""
    fams = {}
    for cr, lid in lineage.items():
        if cr not in creatures or not creatures[cr][1]:
            continue
        bits = seen.get(cr, 0)
        diet = ("omnivore" if bits & PLANT_BIT and bits & ~PLANT_BIT else "herbivore" if bits & PLANT_BIT
                else "carnivore" if bits else "blind")
        f = fams.setdefault(lid, {"id": lid, "creatures": 0, "cells": 0, "energy": 0.0, "per": [], "diets": {}})
        e, _, es = creatures[cr]
        f["creatures"] += 1
        f["cells"] += len(es)
        f["energy"] += e
        f["per"].append(e)
        f["diets"][diet] = f["diets"].get(diet, 0) + 1
    out = []
    for f in fams.values():
        f["diet"] = max(f["diets"], key=f["diets"].get)
        f["creature_median"] = round(st.median(f.pop("per")), 1)
        f["energy"] = round(f["energy"])
        f["name"] = names.get(f["id"])
        out.append(f)
    out.sort(key=lambda f: -f["energy"])
    by_diet = {}
    for f in out:
        for d, n in f["diets"].items():
            by_diet[d] = by_diet.get(d, 0) + n
    return out[:25], by_diet, len(out)


def summarize(cells):
    creatures = {}
    for cid, (cr, typ, e) in cells.items():
        if not cr:
            continue
        d = creatures.setdefault(cr, [0.0, False, []])
        d[0] += e
        d[1] |= typ == "attacker"
        d[2].append(e)
    out = {}
    for kind, animal in (("plants", False), ("animals", True)):
        group = [d for d in creatures.values() if d[1] == animal]
        ce = [e for d in group for e in d[2]]
        if not ce:
            out[kind] = None
            continue
        hist = [0] * BINS
        for e in ce:
            hist[min(BINS - 1, int(e // BIN))] += 1
        out[kind] = {"creatures": len(group), "cells": len(ce), "energy": round(sum(ce)),
                     "cell_median": round(st.median(ce), 1), "cell_mean": round(st.mean(ce), 1),
                     "creature_median": round(st.median([d[0] for d in group]), 1),
                     "cells_per_creature": round(len(ce) / len(group), 2),
                     "starving": round(sum(e < 50 for e in ce) / len(ce), 4),
                     "well_fed": round(sum(e > 150 for e in ce) / len(ce), 4),
                     "hist": [round(h / len(ce), 4) for h in hist]}
    return out, creatures


class Energy:
    def __init__(self, path):
        self.path = path
        self.data = {"t": None, "latest": None, "history": []}
        if os.path.exists(path):
            try:
                with open(path) as f:
                    self.data.update(json.load(f))
            except ValueError:
                pass

    def scan(self, alien, names=None):
        t0 = time.time()
        cells, lineage, seen = collect(alien)
        try:
            alien.call("clear_selection", {})
        except Exception:
            pass
        try:
            total = alien.call("get_statistics", {"max_lineages": 0}).get("total_energy")
        except Exception:
            total = None
        s, creatures = summarize(cells)
        try:
            s["families"], s["animals_by_diet"], s["animal_families"] = families(creatures, lineage, seen, names or {})
        except Exception as e:
            s["families"], s["families_error"] = [], repr(e)[:200]
        now = time.time()
        s.update({"cells_seen": len(cells), "world_energy": round(total) if total else None,
                  "seconds": round(now - t0)})
        p, a = s.get("plants") or {}, s.get("animals") or {}
        self.data["history"].append([round(now), p.get("cell_median"), a.get("cell_median"),
                                     p.get("energy"), a.get("energy"), p.get("creature_median"), a.get("creature_median")])
        self.data["history"] = self.data["history"][-3000:]
        self.data["latest"], self.data["t"] = s, now
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f)
        os.replace(tmp, self.path)
        return s
