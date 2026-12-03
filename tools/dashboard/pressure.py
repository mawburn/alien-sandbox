"""Predator pressure: how hard animals are being hunted, worked out from what the dashboard already keeps.

No requests to ALIEN. It combines:
- bites.json: every bite scan (animal and plant bites caught in the act), the bites of the last hour with
  their places, and per attacker family which families it bit;
- history.csv: how many animals and animal-hunters (omnivores + carnivores) there were, every DIET_S;
- zones.json: animals and hunters per region of the hunting-zone grid;
- the family profiles: how many members each family has right now.

Carnivore emergence ("carnivores" in the result): how many creatures have sensors that look only for animals
(history.csv carnivores column), what share of all caught bites hit animals, and per attacker family how its
own bites split between plants and animals (bites.py logs that per scan): a family whose bites move from
plants to meat is turning carnivore, whatever its sensors say.

Pressure is given per head of prey: animal bites per 1,000 animals in a scan, hunters per 100 animals,
bites per 100 animals in a region, and per prey family bites per 1,000 members. Bites are a snapshot of
one cycle per attacker (see bites.py), so these are rates of bites caught in the act, not of all bites.
"""
import bisect
import csv
import json
import os
import time

WEEK_S = 7 * 86400
MATCH_S = 600                 # a diet reading counts for a scan if it is this close in time
RECENT_S = 3600
CACHE_S = 30
MIN_BITES = 5                 # a family needs this many caught bites before its diet is judged
RECENT_DIET_S = 6 * 3600      # "now" window for a family's diet; the 6-48 h before it is "before"
MAX_POINTS = 400


def diet_of(share):
    if share is None:
        return None
    return "grazer" if share < 0.2 else "mixed" if share < 0.5 else "mostly meat" if share < 0.8 else "carnivore"


def _carnivore_rows(path, since):
    """[(t, carnivores, omnivores, herbivores, animals)] from history.csv rows with diet data."""
    out = []
    try:
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                t, c = _num(r.get("t")), _num(r.get("carnivores"))
                if t is None or c is None or t < since:
                    continue
                out.append((t, int(c), int(_num(r.get("omnivores")) or 0), int(_num(r.get("herbivores")) or 0),
                            int(_num(r.get("animals")) or 0)))
    except OSError:
        pass
    step = max(1, len(out) // MAX_POINTS)        # thin out evenly, always keeping the newest
    return out[::-1][::step][::-1]


def _load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def _diet_rows(path):
    """[(t, animals, hunters)] for history.csv rows that have diet data, oldest first."""
    out = []
    try:
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                t, a = _num(r.get("t")), _num(r.get("animals"))
                if t is None or a is None:
                    continue
                o, c = _num(r.get("omnivores")), _num(r.get("carnivores"))
                h = (o or 0) + (c or 0) if (o is not None or c is not None) else None
                out.append((t, int(a), int(h) if h is not None else None))
    except OSError:
        pass
    return out


def _nearest(rows, times, t):
    i = bisect.bisect_left(times, t)
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(rows) and abs(rows[j][0] - t) <= MATCH_S:
            if best is None or abs(rows[j][0] - t) < abs(best[0] - t):
                best = rows[j]
    return best


def _ratio(n, d, k):
    return round(n / d * k, 2) if n is not None and d else None


class Pressure:
    def __init__(self, bites_path, zones_path, history_path, store):
        self.bites_path, self.zones_path, self.history_path, self.store = bites_path, zones_path, history_path, store
        self.cache = (0, None)

    def get(self):
        if self.cache[1] is not None and time.time() - self.cache[0] < CACHE_S:
            return self.cache[1]
        out = self.compute()
        self.cache = (time.time(), out)
        return out

    def compute(self):
        now = time.time()
        b = _load(self.bites_path, {})
        rows = _diet_rows(self.history_path)
        times = [r[0] for r in rows]

        timeline = []
        for h in b.get("history", []):
            t, animal_bites, plant_bites = h[0], h[1], h[2]
            if t < now - WEEK_S:
                continue
            d = _nearest(rows, times, t)
            animals, hunters = (d[1], d[2]) if d else (None, None)
            timeline.append({"t": t, "animal_bites": animal_bites, "plant_bites": plant_bites,
                             "animals": animals, "hunters": hunters,
                             "per_1000": _ratio(animal_bites, animals, 1000),
                             "hunters_per_100": _ratio(hunters, animals, 100)})

        # regions
        z = _load(self.zones_path, None) or {}
        recent = [r for r in b.get("recent", []) if r.get("t", 0) > now - RECENT_S]
        cells = []
        for c in z.get("cells", []):
            n = sum(1 for r in recent if c["x"] <= r["x"] < c["x"] + c["w"] and c["y"] <= r["y"] < c["y"] + c["h"])
            cells.append({"x": c["x"], "y": c["y"], "w": c["w"], "h": c["h"], "animals": c.get("animals", 0),
                          "hunters": c.get("hunters", 0), "bites": n,
                          "per_100": _ratio(n, c.get("animals"), 100)})
        zones = {"t": z.get("t"), "cols": z.get("cols"), "rows": z.get("rows"), "world": z.get("world"),
                 "cells": cells, "bites_window_s": RECENT_S}

        # prey families
        profs = {str(p["id"]): p for p in (self.store.data.get("profiles", []) if self.store else [])}
        prey = {}
        for aid, f in (b.get("families") or {}).items():
            for vid, n in (f.get("victims") or {}).items():
                if vid == "other":
                    continue
                v = prey.setdefault(vid, {"bites": 0, "own": 0, "by": {}, "name": None})
                v["bites"] += n
                if vid == aid:
                    v["own"] += n
                v["by"][aid] = v["by"].get(aid, 0) + n
                v["name"] = v["name"] or (f.get("victim_names") or {}).get(vid)
        fam_names = {}                    # best known name per family: a real name beats "Family #id"
        for aid, f in (b.get("families") or {}).items():
            for lid, nm in [(aid, f.get("name"))] + list((f.get("victim_names") or {}).items()):
                if nm and (lid not in fam_names or fam_names[lid].startswith("Family #")):
                    fam_names[lid] = nm

        def name(lid, fallback=None):
            p = profs.get(lid)
            return (p or {}).get("name") or fam_names.get(lid) or fallback or f"Family #{lid}"

        victims = []
        for vid, v in sorted(prey.items(), key=lambda x: -x[1]["bites"])[:12]:
            members = (profs.get(vid) or {}).get("creatures")
            by = sorted(v["by"].items(), key=lambda x: -x[1])[:3]
            victims.append({"id": vid, "name": name(vid, v["name"]), "members": members, "bites": v["bites"],
                            "per_1000": _ratio(v["bites"], members, 1000), "own": v["own"],
                            "by": [{"id": a, "name": name(a), "bites": n} for a, n in by]})

        # right now
        last = timeline[-1] if timeline else None
        d = rows[-1] if rows else None
        six = [e for e in timeline if e["t"] > now - 6 * 3600 and e["per_1000"] is not None]
        nowd = {"animals": d[1] if d else None, "hunters": d[2] if d else None,
                "bites_last_scan": last["animal_bites"] if last else None,
                "per_1000_last_scan": last["per_1000"] if last else None,
                "per_1000_avg_6h": round(sum(e["per_1000"] for e in six) / len(six), 2) if six else None,
                "scans_6h": len(six)}

        return {"t": now, "since": b.get("since"), "timeline": timeline, "zones": zones,
                "victims": victims, "now": nowd, "carnivores": self.carnivores(b, timeline, profs, name, now)}

    def carnivores(self, b, timeline, profs, name, now):
        series = [{"t": t, "carnivores": c, "omnivores": o, "herbivores": h, "animals": a}
                  for t, c, o, h, a in _carnivore_rows(self.history_path, now - WEEK_S)]
        # share of caught bites that hit animals, per scan
        meat = [{"t": e["t"], "meat_share": round(e["animal_bites"] / (e["animal_bites"] + e["plant_bites"]), 3)}
                for e in timeline if e["animal_bites"] + e["plant_bites"] > 0]

        fams, logged_since = [], None
        for lid, f in (b.get("families") or {}).items():
            log = f.get("log") or []
            if lid == "other" or not log:
                continue
            logged_since = min(logged_since or log[0][0], log[0][0])
            def window(lo, hi):
                a = sum(e[1] for e in log if lo < e[0] <= hi)
                p = sum(e[2] for e in log if lo < e[0] <= hi)
                return a, p, (round(a / (a + p), 3) if a + p >= MIN_BITES else None)
            a_all, p_all, s_all = window(0, now)
            a6, p6, s6 = window(now - RECENT_DIET_S, now)
            ab, pb, sb = window(now - 48 * 3600, now - RECENT_DIET_S)
            if a_all + p_all < MIN_BITES:
                continue
            share = s6 if s6 is not None else s_all
            prof = profs.get(lid) or {}
            fams.append({"id": lid, "name": name(lid, f.get("name")), "members": prof.get("creatures"),
                         "senses": prof.get("kind"), "animal_bites": a_all, "plant_bites": p_all,
                         "share": share, "share_6h": s6, "share_before": sb,
                         "change": round(s6 - sb, 3) if s6 is not None and sb is not None else None,
                         "diet": diet_of(share), "last_bite": log[-1][0],
                         "emerging": bool(share is not None and share >= 0.5 and
                                          (sb is None or s6 is None or s6 - sb >= 0.15))})
        fams.sort(key=lambda x: (-(x["share"] or 0), -(x["animal_bites"] + x["plant_bites"])))
        last = series[-1] if series else {}
        recent_meat = [m["meat_share"] for m in meat if m["t"] > now - RECENT_DIET_S]
        return {"series": series, "meat": meat, "families": fams[:15], "logged_since": logged_since,
                "min_bites": MIN_BITES,
                "now": {"carnivores": last.get("carnivores"), "animals": last.get("animals"),
                        "meat_share_6h": round(sum(recent_meat) / len(recent_meat), 3) if recent_meat else None,
                        "meat_families": sum(1 for x in fams if (x["share"] or 0) >= 0.5),
                        "judged_families": len(fams)}}
