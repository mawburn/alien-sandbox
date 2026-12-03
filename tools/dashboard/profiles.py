"""Profiles of the largest lineages (families) for the dashboard: what kind of creature each is,
its body plan, the rare parts that mutants have grown, how it moves and what it senses, how likely
each kind of mutation is, and a few of its genome variants.

Everything comes from summarize_genomes (one call per lineage) and get_genome (one call per variant).
"""
import json
import os
import re
import time

KINDS = {
    "Brain wiring": ["neuronMutation1", "neuronMutation2", "connectionMutation1", "connectionMutation2"],
    "Cell settings": ["cellTypePropertiesMutation1", "cellTypePropertiesMutation2", "cellTypeModeMutation"],
    "Cell type swap": ["cellTypeMutation"],
    "Body shape": ["geometryMutation1", "geometryMutation2"],
    "Grow or shrink body": ["addNodeMutation", "deleteNodeMutation", "extendGeneMutation", "trimGeneMutation",
                            "voidMutation", "copyNodeSectionMutation", "moveNodeSectionMutation"],
    "Gene shuffles": ["addGeneMutation", "duplicateGeneMutation", "deleteGeneMutation", "swapGeneMutation"],
    "Reproduction": ["constructorMutation1", "constructorMutation2"],
    "Colour": ["customizationMutation"],
}
ALL_KINDS = [k for ks in KINDS.values() for k in ks]
FIXED_FIELDS = [{"level": "node", "path": "cellType.sensor.mode.*.restrictToColors"},
                {"level": "node", "path": "cellType.muscle.mode"},
                {"level": "node", "path": "constructor.autoTriggerInterval"}]
FIELDS = FIXED_FIELDS + [{"level": "genome", "path": f"mutationRates.{k}.*"} for k in ALL_KINDS]
PLANT_BIT = 128
MOVES = {"directMovement": "swims straight at things", "manualCrawling": "crawls", "autoCrawling": "crawls",
         "manualBending": "wriggles", "autoBending": "wriggles"}


def _int(s):
    return int(s.replace(",", ""))


def _most_frequent(line):
    """'Most frequent: a (3), {"x":{}} (2).' -> [('a', 3), ('{"x":{}}', 2)]"""
    m = re.search(r"Most frequent: (.*)$", line)
    if not m:
        return []
    parts = re.split(r" \(([\d,]+)\)(?:, |\.?$)", m.group(1))
    return [(parts[i].strip(), _int(parts[i + 1])) for i in range(0, len(parts) - 1, 2)]


def parse_summary(text):
    out = {"parts": {}, "fields": {}}
    m = re.match(r"\s*([\d,]+) creatures? with ([\d,]+) genomes?", text)
    out["creatures"], out["genomes"] = (_int(m.group(1)), _int(m.group(2))) if m else (0, 0)
    m = re.search(r"Nodes per genome: (\d+) to (\d+), mean ([\d.]+)", text)
    if m:
        out["nodes_min"], out["nodes_max"], out["nodes_mean"] = int(m.group(1)), int(m.group(2)), float(m.group(3))
    m = re.search(r"Nodes per cell type: (.*)", text)
    if m:
        for name, n in re.findall(r"(\w+) ([\d,]+)", m.group(1)):
            out["parts"][name] = _int(n)
    m = re.search(r"Nodes per color: (.*)", text)
    out["colors"] = {int(c): _int(n) for c, n in re.findall(r"color (\d+): ([\d,]+)", m.group(1))} if m else {}
    for line in text.splitlines():
        m = re.match(r"fields\[(\d+)\] \([^)]*\): ([\d,]+) values(?:, [\d,]+ numbers from \S+ to \S+, mean ([\d.e-]+))?", line)
        if m:
            out["fields"][int(m.group(1))] = {"values": _int(m.group(2)),
                                              "mean": float(m.group(3).rstrip(".")) if m.group(3) else None,
                                              "top": _most_frequent(line)}
    m = re.search(r"get_genome: ([\d, ]+)", text)
    out["examples"] = [s.strip() for s in m.group(1).split(",")] if m else []
    return out


def body_of(genome):
    """The cells a genome builds, in order, as short descriptions."""
    cells = []
    for g in genome.get("genes", []):
        for n in g.get("nodes", []):
            ct = n.get("cellType") or {"base": {}}
            kind = next(iter(ct))
            cell = {"type": kind}
            if kind == "sensor":
                det = (ct[kind].get("mode") or {}).get("detectCreature") or {}
                colors = det.get("restrictToColors", 1023)
                cell["sees"] = ("plants" if colors == PLANT_BIT else
                                "animals" if not colors & PLANT_BIT else "anything")
            if kind == "muscle":
                cell["mode"] = next(iter((ct[kind].get("mode") or {"?": 0})))
            if n.get("constructor"):
                cell["makes_offspring"] = True
            cells.append(cell)
    return cells


def classify(s):
    parts, f, n = s["parts"], s["fields"], max(s["creatures"], 1)
    if not parts.get("attacker"):
        return "Plant", "plant"
    sens = f.get(0, {}).get("top", [])
    plants_only = sum(c for v, c in sens if v.isdigit() and int(v) == PLANT_BIT)
    animals = sum(c for v, c in sens if v.isdigit() and int(v) & ~PLANT_BIT and not int(v) & PLANT_BIT)
    both = sum(c for v, c in sens if v.isdigit() and int(v) & PLANT_BIT and int(v) != PLANT_BIT)
    sees_plants, sees_animals = (plants_only + both) / n, (animals + both) / n
    if not parts.get("sensor"):
        return "Eyeless biter", "blind"
    if sees_plants > 0.5 and sees_animals > 0.5:
        return "Omnivore", "omnivore"
    if sees_animals > 0.5:
        return "Carnivore", "carnivore"
    return "Herbivore", "herbivore"


def profile(alien, lid, stat):
    text = alien.call("summarize_genomes", {"restrict_to_selection": False, "count_per_creature": True,
                                            "where": {"lineage_ids": [lid]}, "fields": FIELDS})
    s = parse_summary(text if isinstance(text, str) else "")
    n = max(s["creatures"], 1)
    kind, key = classify(s)
    f = s["fields"]

    # how many of each part a creature has, and parts only some creatures have (mutants)
    per = {t: round(c / n, 2) for t, c in sorted(s["parts"].items(), key=lambda x: -x[1])}
    rare = [{"type": t, "creatures_est": c, "share": round(c / n, 3)} for t, c in s["parts"].items() if c / n < 0.5]
    rare.sort(key=lambda r: -r["creatures_est"])

    moves = []
    for v, c in f.get(1, {}).get("top", []):
        m = re.match(r'\{"(\w+)"', v)
        if m:
            moves.append({"mode": m.group(1), "text": MOVES.get(m.group(1), m.group(1)), "count": c})
    trigger = f.get(2, {}).get("mean")

    # mutation chances: the field mean is over every sub-value, so mean * values / creatures is the
    # sum per genome
    rates = {}
    for i, k in enumerate(ALL_KINDS):
        fi = f.get(len(FIXED_FIELDS) + i)
        rates[k] = (fi["mean"] or 0) * fi["values"] / n if fi else 0
    groups = [{"name": g, "rate": round(sum(rates[k] for k in ks), 6)} for g, ks in KINDS.items()]

    variants = []
    for cell in s["examples"][:3 if key != "plant" else 1]:
        try:
            g = alien.call("get_genome", {"object_id": cell})
        except Exception:
            continue
        if isinstance(g, dict):
            variants.append({"name": g.get("name"), "genes": [x.get("name") for x in g.get("genes", [])],
                             "body": body_of(g)})
    name = next((v["name"] for v in variants if v.get("name")), None)
    if key != "plant" and name and "plant" in name.lower():
        kind = "Plant turned biter"           # a plant family that grew an attacker cell

    return {"id": lid, "name": name, "kind": kind, "kind_key": key,
            "creatures": s["creatures"], "genomes": s["genomes"],
            "nodes_min": s.get("nodes_min"), "nodes_max": s.get("nodes_max"), "nodes_mean": s.get("nodes_mean"),
            "generation": stat.get("average_generation"), "ever_born": stat.get("created_creatures"),
            "cells_per_creature": stat.get("average_cells_per_creature"),
            "parts_per_creature": per, "rare_parts": rare, "moves": moves,
            "offspring_every": trigger, "mutation_groups": groups,
            "mutation_total": round(sum(g["rate"] for g in groups), 6),
            "colors": s["colors"], "variants": variants, "examples": s["examples"][:20]}


def pick_lineages(alien, stats):
    """The 10 largest lineages, plus the 5 largest animal ones (which are usually far smaller)."""
    top = {l["lineage_id"]: l for l in stats.get("largest_lineages", [])}
    text = alien.call("summarize_genomes", {"restrict_to_selection": False,
                                            "where": {"has_node": {"cell_types": ["attacker"]}}})
    m = re.search(r"Largest lineages: (.*)", text if isinstance(text, str) else "")
    animal_ids = [int(x) for x in re.findall(r"(\d+) \([\d,]+ creatures?\)", m.group(1))] if m else []
    for lid in animal_ids:
        top.setdefault(lid, {"lineage_id": lid})
    return top


def collect(alien, stats):
    out = []
    for lid, st in pick_lineages(alien, stats).items():
        p = profile(alien, lid, st)
        if p["creatures"]:
            out.append(p)
    return out


class Store:
    """Keeps the latest profiles plus each lineage's history, in profiles.json."""
    def __init__(self, path):
        self.path = path
        self.data = {"updated": None, "profiles": [], "lineages": {}}
        if os.path.exists(path):
            try:
                with open(path) as f:
                    self.data = json.load(f)
            except ValueError:
                pass

    def update(self, profiles):
        now = time.time()
        for p in profiles:
            rec = self.data["lineages"].setdefault(str(p["id"]), {"first_seen": now, "first": None, "history": []})
            if rec["first"] is None:
                rec["first"] = {"nodes_mean": p["nodes_mean"], "mutation_total": p["mutation_total"],
                                "generation": p["generation"], "parts_per_creature": p["parts_per_creature"],
                                "offspring_every": p["offspring_every"]}
            rec["history"].append([round(now), p["creatures"], p["nodes_mean"], p["genomes"]])
            rec["history"] = rec["history"][-2000:]
            p["first_seen"], p["first"], p["history"] = rec["first_seen"], rec["first"], rec["history"]
        self.data["profiles"] = profiles
        self.data["updated"] = now
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f)
        os.replace(tmp, self.path)
