"""Bites and likely kills, measured from the attacker cells themselves.

ALIEN has no attack or death log, but every attacker cell writes what its last bite stole into its own
signal (channel #2 = stolen energy / 10, written when it is triggered). So a scan can:

1. find every cell in the regions that hold animals (find_objects, in small squares so no square hits
   its 500-result cap),
2. read the signal of every attacker cell (inspect_objects, 20 at a time): triggered and stole > 0
   means it landed a bite in its last cycle,
3. name the victim: right away, a tiny find_objects around the biter, and the nearest cell of another
   creature within reach (attack radius 2) in that same snapshot. Creatures move about 60 units per
   real second at full speed, so positions from earlier in the scan would be useless. A plant cell
   (colour 7) makes it a plant bite, anything else an animal bite; the victim's family is read at once.

A scan is a snapshot of one cycle (6 time steps) per attacker, so counts are "caught in the act",
not every bite. Kills cannot be told apart: creatures turn over so fast (most animal cells are gone
within a minute of real time) that a bitten animal disappearing proves nothing.
find_objects replaces ALIEN's selection, so the scan clears it when done.
"""
import json
import math
import os
import time

PLANT_COLOR = 7
REACH = 3.0                    # attack radius 2, plus a little for movement between find and inspect
RECENT_S = 3600
LOG_S = 7 * 86400              # per-family bite log kept this long (for carnivore emergence)


def _find(alien, x, y, r):
    res = alien.call("find_objects", {"x": x, "y": y, "radius": r, "max_results": 500})
    return res.get("found", 0), res.get("results", [])


def collect_cells(alien, regions):
    """All cells inside the regions: id -> (x, y, creature id, colour, cell type)."""
    cells = {}

    def take(results):
        for o in results:
            if o.get("kind") == "cell":
                cells[o["id"]] = (o["position"][0], o["position"][1], o.get("creature_id"),
                                  o.get("color"), o.get("cell_type"))

    for (x1, y1, x2, y2) in regions:
        y = y1 + 50
        while y < y2 + 50:
            x = x1 + 50
            while x < x2 + 50:
                found, res = _find(alien, x, y, 71)
                if found > 500:                       # too dense: four smaller squares
                    for dx in (-25, 25):
                        for dy in (-25, 25):
                            take(_find(alien, x + dx, y + dy, 36)[1])
                else:
                    take(res)
                x += 100
            y += 100
    return cells


class Bites:
    def __init__(self, path):
        self.path = path
        self.data = {"t": None, "scan": None, "recent": [], "families": {}, "history": [], "since": time.time()}
        if os.path.exists(path):
            try:
                with open(path) as f:
                    self.data.update(json.load(f))
            except ValueError:
                pass
        self.data.pop("pending", None)

    def public(self):
        """Everything but the per-family logs (they are only for pressure.py and would bloat /api/state)."""
        return {**self.data, "families": {k: {x: y for x, y in f.items() if x != "log"}
                                          for k, f in self.data.get("families", {}).items()}}

    def _victim(self, alien, attacker_id, x, y):
        """The nearest cell of another creature within reach of the attacker, in one fresh snapshot."""
        _, res = _find(alien, x, y, 8)
        me = next((o for o in res if o["id"] == attacker_id), None)
        if me is None:
            return None
        mx, my = me["position"]
        best, bd = None, REACH
        for o in res:
            if o.get("kind") != "cell" or o.get("creature_id") == me.get("creature_id"):
                continue
            d = math.hypot(o["position"][0] - mx, o["position"][1] - my)
            if d < bd:
                best, bd = o, d
        return best

    def scan(self, alien, zones, families):
        """zones: the hunting-zone grid (regions without animals are skipped).
        families: {lineage id: name} of the profiled families."""
        t0 = time.time()
        if zones and zones.get("cells"):
            regions = [(c["x"], c["y"], c["x"] + c["w"], c["y"] + c["h"]) for c in zones["cells"] if c["animals"]]
        else:
            regions = [(0, 0, 6800, 5280)]
        cells = collect_cells(alien, regions)
        attackers = [cid for cid, c in cells.items() if c[4] == "attacker"]

        def name(lid):
            return families.get(lid) or (f"Family #{lid}" if lid is not None else "Unknown")

        triggered = 0
        plant_bites, animal_bites, unknown = 0, [], 0
        plant_by_family = {}           # attacker family -> plant bites this scan
        for i in range(0, len(attackers), 20):
            res = alien.call("inspect_objects", {"ids": attackers[i:i + 20], "complete": True})
            landed = []
            for o in res.get("objects", []):
                ob = o["object"]
                sig = ((ob["type"].get("cell") or {}).get("neuralActivity") or {}).get("signals") or [0] * 8
                if abs(sig[0]) < 0.1:
                    continue
                triggered += 1
                if sig[2] > 0:
                    landed.append((ob, (o.get("creature") or {}).get("lineageId"), sig[2] * 10))
            if not landed:
                continue
            victims = []
            for ob, lin, energy in landed:
                v = self._victim(alien, ob["id"], ob["pos"][0], ob["pos"][1])
                if v is None:
                    unknown += 1
                elif v.get("color") == PLANT_COLOR:
                    plant_bites += 1
                    plant_by_family[lin] = plant_by_family.get(lin, 0) + 1
                else:
                    victims.append((ob, lin, energy, v))
            if victims:
                vres = alien.call("inspect_objects", {"ids": [v["id"] for *_, v in victims]})
                vlin = {o["object"]["id"]: (o.get("creature") or {}).get("lineageId") for o in vres.get("objects", [])}
                for ob, lin, energy, v in victims:
                    animal_bites.append({"family": lin, "victim": vlin.get(v["id"]), "energy": round(energy, 1),
                                         "x": round(ob["pos"][0]), "y": round(ob["pos"][1])})
        try:
            alien.call("clear_selection", {})
        except Exception:
            pass

        now = time.time()
        fams = self.data["families"]
        for b in animal_bites:
            lid = str(b["family"]) if b["family"] is not None else "other"
            f = fams.setdefault(lid, {"bites": 0, "energy": 0.0, "victims": {}, "victim_names": {}})
            f["name"] = name(b["family"])
            f["bites"] += 1
            f["energy"] = round(f["energy"] + b["energy"], 1)
            vkey = str(b["victim"]) if b["victim"] is not None else "other"
            f["victims"][vkey] = f["victims"].get(vkey, 0) + 1
            f["victim_names"][vkey] = name(b["victim"])
            self.data["recent"].append({"t": round(now), "x": b["x"], "y": b["y"], "family": lid,
                                        "own": b["victim"] is not None and b["victim"] == b["family"],
                                        "victim": str(b["victim"]) if b["victim"] is not None else None})

        # per family: plant bites too, and a log of this scan's bites, so a family drifting from plants
        # to meat shows up (pressure.py turns it into the carnivore-emergence view)
        animal_by_family = {}
        for b in animal_bites:
            animal_by_family[b["family"]] = animal_by_family.get(b["family"], 0) + 1
        for lin in set(animal_by_family) | set(plant_by_family):
            lid = str(lin) if lin is not None else "other"
            f = fams.setdefault(lid, {"bites": 0, "energy": 0.0, "victims": {}, "victim_names": {}})
            f.setdefault("name", name(lin))
            pb = plant_by_family.get(lin, 0)
            f["plant_bites"] = f.get("plant_bites", 0) + pb
            f["log"] = [e for e in f.get("log", []) if e[0] > now - LOG_S] + [[round(now), animal_by_family.get(lin, 0), pb]]

        self.data["recent"] = [r for r in self.data["recent"] if r["t"] > now - RECENT_S][-3000:]
        self.data["scan"] = {"attackers": len(attackers), "triggered": triggered,
                             "landed": plant_bites + len(animal_bites) + unknown,
                             "on_plants": plant_bites, "on_animals": len(animal_bites), "unknown": unknown,
                             "energy_from_animals": round(sum(b["energy"] for b in animal_bites), 1),
                             "seconds": round(time.time() - t0, 1)}
        self.data["history"].append([round(now), len(animal_bites), plant_bites, triggered])
        self.data["history"] = self.data["history"][-5000:]
        self.data["t"] = now
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f)
        os.replace(tmp, self.path)
        return self.data
