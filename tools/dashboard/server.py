"""A small web dashboard for the running ALIEN world.

One background thread asks ALIEN for its numbers every POLL_S seconds, counts the creatures by diet
every DIET_S seconds and takes a picture every SHOT_S seconds. Every reading is kept in history.csv
(so graphs survive a restart and can go back days); the page asks for a time range and gets the
readings averaged down to at most MAX_POINTS points. Opening more tabs sends ALIEN nothing extra.
Every request to ALIEN shows up as a line in its console: about 2 lines every POLL_S seconds and
5 more every DIET_S seconds.

Diets are read from the genomes: an animal is a creature with an attacker cell, and what it hunts
for is what its sensors look for (plant colour only, other colours only, or both). Its attackers
bite whatever they touch, so this is what it steers towards, not a strict menu.

Hunting zones: every ZONE_S seconds the world is cut into a grid and, per region, the animals and the
animals that hunt animals (a sensor looking for non-plant colours) are counted. Where both are present,
animals can attack animals. ALIEN does not report attacks or deaths, so this shows where it can happen.

Bites: every BITE_S seconds bites.py reads every attacker cell near animals. Each one records what its
last bite stole, so the scan counts bites caught in the act, what was bitten (plant or animal, and which
family) and where. See bites.py; it is about 1,500 short requests per scan.

Energy: every ENERGY_S seconds energy.py reads the energy of every cell in the world and compares plants
with animals (per cell, per creature, in total, and how it is spread). About 3,000-4,000 short requests.

Booms and die-offs: events.py logs families that boom, collapse or die out and groups (plants, animals,
each diet, the seeded colours) that crash or boom, in events.json; /api/events serves it. It reads the
top-10 families from the poll it already makes and the diet counts; families it follows after they drop
out of the top 10 cost one summarize_genomes count each every 3 minutes (at most 25, so at most ~8 short
requests a minute, usually 1-3), from its own worker thread.

Zoom: /api/view.jpg?cx=..&cy=..&w=.. renders any part of the world on request (one picture per request).

Family snapshot: /api/creature.jpg?id=<lineage> finds where a group of that family is on the map (a few
living members, centred on the one with the most relatives around it) and renders that spot, cached for
CREATURE_CACHE_S; the X-Members header says how many of the family are in view. /api/creatures also carries the world's colour palette (refreshed every
PALETTE_S), so the page can show each family in the colour ALIEN draws it.

Usage: python server.py        then open http://localhost:8770
"""
import base64
import csv
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from alien_mcp import AlienMCP
import profiles
import bites as bites_mod
import energy as energy_mod
import pressure as pressure_mod
import events as events_mod

PORT = 8770
POLL_S = 10
DIET_S = 60
PROFILE_S = 300                      # family profiles: about 30 requests every 5 minutes
store = profiles.Store(os.path.join(HERE, "profiles.json"))
SHOT_S = 30
MAX_POINTS = 500
HISTORY_FILE = os.path.join(HERE, "history.csv")
DIET = ["plants", "animals", "herbivores", "omnivores", "carnivores", "blind",
        "red_hunters", "pink_herbivores", "yellow_omnivores", "blue_omnivores"]
SEEDED = {"red_hunters": 3, "pink_herbivores": 4, "yellow_omnivores": 5, "blue_omnivores": 0}   # seeded animal kinds by cell colour
FIELDS = ["t", "time_step", "tps", "cells", "lineages", "energy_particles", "solid_objects",
          "total_energy"] + DIET

PLANT_BIT = 128                      # plants are colour 7
SENSOR_COLORS = "cellType.sensor.mode.*.restrictToColors"
SEES_PLANTS = [v for v in range(1, 1024) if v & PLANT_BIT]
SEES_ANIMALS = [v for v in range(1, 1024) if v & ~PLANT_BIT]

WORLD_W, WORLD_H = 6800, 5280
ZONE_S = 300
ZONE_COLS, ZONE_ROWS = 8, 6
ZONES_FILE = os.path.join(HERE, "zones.json")
BITE_S = 180
ENERGY_S = 600
energy_log = energy_mod.Energy(os.path.join(HERE, "energy.json"))
bite_log = bites_mod.Bites(os.path.join(HERE, "bites.json"))
events_log = events_mod.Events(os.path.join(HERE, "events.json"), HISTORY_FILE, store)
pressure = pressure_mod.Pressure(os.path.join(HERE, "bites.json"), os.path.join(HERE, "zones.json"),
                                 HISTORY_FILE, store)

state = {"zones": None, "connected": False, "error": None, "latest": None, "diet": None, "lineages": [],
         "real_time": None, "running": None, "history": [], "shot": None, "shot_at": None}
lock = threading.Lock()


def num(v):
    return float(v) if v not in (None, "") else None


def load_history():
    """All readings; rewrites the file if it was written with older columns."""
    if not os.path.exists(HISTORY_FILE):
        return []
    with open(HISTORY_FILE, newline="") as f:
        reader = csv.DictReader(f)
        rows = [{k: num(row.get(k)) for k in FIELDS} for row in reader]
        old_header = reader.fieldnames != FIELDS
    if old_header:
        with open(HISTORY_FILE, "w", newline="") as f:
            w = csv.DictWriter(f, FIELDS)
            w.writeheader()
            w.writerows(rows)
    return rows


def append_history(row):
    new = not os.path.exists(HISTORY_FILE)
    with open(HISTORY_FILE, "a", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)


def screenshot(alien):
    r = alien._rpc("tools/call", {"name": "take_screenshot",
                                  "arguments": {"center_x": 3400, "center_y": 2640, "visible_width": 6800,
                                                "width": 1024, "height": 795}})
    for c in (r or {}).get("content", []):
        if c.get("type") == "image":
            return base64.b64decode(c["data"])
    return None


def count(alien, where=None):
    args = {"restrict_to_selection": False}
    if where:
        args["where"] = where
    text = alien.call("summarize_genomes", args)
    m = re.match(r"\s*([\d,]+) creatures?\b", text if isinstance(text, str) else "")
    if m:
        return int(m.group(1).replace(",", ""))
    if isinstance(text, str) and text.lstrip().lower().startswith(("no ", "0 ")):
        return 0
    raise RuntimeError(f"unexpected summarize_genomes reply: {str(text)[:120]}")


def diet(alien):
    def sensors(colors=None):
        node = {"cell_types": ["sensor"]}
        if colors:
            node["conditions"] = [{"path": SENSOR_COLORS, "in": colors}]
        return count(alien, {"min_cells": 2, "has_node": node})

    total = count(alien)
    animals = count(alien, {"has_node": {"cell_types": ["attacker"]}})
    with_sensor, plants_seen, animals_seen = sensors(), sensors(SEES_PLANTS), sensors(SEES_ANIMALS)
    return {"plants": total - animals,
            "animals": animals,
            "herbivores": with_sensor - animals_seen,           # look for plants only
            "carnivores": with_sensor - plants_seen,            # look for animals only
            "omnivores": plants_seen + animals_seen - with_sensor,
            "blind": max(0, animals - with_sensor),
            **{k: count(alien, {"cell_colors": [c], "min_cells": 2}) for k, c in SEEDED.items()}}


def zones(alien):
    """Animals and animal-hunters per grid region. Hunters are only counted where there are animals."""
    cw, ch = WORLD_W / ZONE_COLS, WORLD_H / ZONE_ROWS
    out = []
    for r in range(ZONE_ROWS):
        for c in range(ZONE_COLS):
            area = {"x1": c * cw, "y1": r * ch, "x2": (c + 1) * cw, "y2": (r + 1) * ch}
            animals = count(alien, {"area": area, "has_node": {"cell_types": ["attacker"]}})
            hunters = 0
            if animals:
                hunters = count(alien, {"area": area, "min_cells": 2, "has_node": {
                    "cell_types": ["sensor"], "conditions": [{"path": SENSOR_COLORS, "in": SEES_ANIMALS}]}})
            out.append({"col": c, "row": r, "x": area["x1"], "y": area["y1"], "w": cw, "h": ch,
                        "animals": animals, "hunters": min(hunters, animals)})
    return {"t": time.time(), "cols": ZONE_COLS, "rows": ZONE_ROWS, "world": [WORLD_W, WORLD_H], "cells": out}


def zone_worker():
    alien = None
    with lock:
        last = (state["zones"] or {}).get("t") or 0
    time.sleep(max(0, min(ZONE_S, ZONE_S - (time.time() - last))))
    while True:
        try:
            if alien is None:
                alien = AlienMCP()
            z = zones(alien)
            with lock:
                state["zones"] = z
            tmp = ZONES_FILE + ".tmp"
            with open(tmp, "w") as f:
                json.dump(z, f)
            os.replace(tmp, ZONES_FILE)
        except Exception as e:
            alien = None
            print("zones failed:", repr(e)[:200], flush=True)
        time.sleep(ZONE_S)


def bite_worker():
    alien = None
    time.sleep(20)
    while True:
        try:
            if alien is None:
                alien = AlienMCP()
            with lock:
                z = state["zones"]
                fams = {p["id"]: p.get("name") for p in store.data.get("profiles", []) if p.get("name")}
            bite_log.scan(alien, z, fams)
        except Exception as e:
            alien = None
            print("bites failed:", repr(e)[:200], flush=True)
        time.sleep(BITE_S)


def events_worker():
    """Counts the followed families that have dropped out of the top 10 (see events.py)."""
    alien = None
    time.sleep(45)
    while True:
        try:
            if alien is None:
                alien = AlienMCP()
            events_log.check_watched(alien)
        except Exception as e:
            alien = None
            print("events failed:", repr(e)[:200], flush=True)
        time.sleep(60)


def energy_worker():
    alien = None
    last = energy_log.data.get("t") or 0
    time.sleep(max(90, ENERGY_S - (time.time() - last)))     # after the first bite scan
    while True:
        try:
            if alien is None:
                alien = AlienMCP()
            with lock:
                names = {p["id"]: p.get("name") for p in store.data.get("profiles", []) if p.get("name")}
            energy_log.scan(alien, names)
        except Exception as e:
            alien = None
            print("energy failed:", repr(e)[:200], flush=True)
        time.sleep(ENERGY_S)


view_lock = threading.Lock()
view_alien = [None]
view_cache = {}


def view(cx, cy, w):
    """A picture of any part of the world, 1024 x 795, cached for a few seconds."""
    w = min(max(w, 150), WORLD_W)
    key = (round(cx), round(cy), round(w))
    hit = view_cache.get(key)
    if hit and time.time() - hit[0] < 8:
        return hit[1]
    with view_lock:
        try:
            if view_alien[0] is None:
                view_alien[0] = AlienMCP()
            r = view_alien[0]._rpc("tools/call", {"name": "take_screenshot", "arguments": {
                "center_x": cx, "center_y": cy, "visible_width": w, "width": 1024, "height": 795}})
        except Exception:
            view_alien[0] = None
            raise
    for c in (r or {}).get("content", []):
        if c.get("type") == "image":
            img = base64.b64decode(c["data"])
            if len(view_cache) > 40:
                view_cache.clear()
            view_cache[key] = (time.time(), img)
            return img
    return None


CREATURE_CACHE_S = 60
PALETTE_S = 60
creature_cache = {}
palette = {"t": 0, "colors": None}


def _view_call(name, args):
    """One request on the on-demand connection (shared with view())."""
    with view_lock:
        try:
            if view_alien[0] is None:
                view_alien[0] = AlienMCP()
            if name == "take_screenshot":
                return view_alien[0]._rpc("tools/call", {"name": name, "arguments": args})
            return view_alien[0].call(name, args)
        except Exception:
            view_alien[0] = None
            raise


def get_palette():
    """The colours ALIEN draws colours 0-9 in, e.g. ['#3d7bff', ...]."""
    if palette["colors"] is None or time.time() - palette["t"] > PALETTE_S:
        try:
            r = _view_call("get_parameters", {"group": "Visualization"})
            p = next(x for x in r["parameters"] if x["path"] == "Visualization.Customization colors")
            palette.update(t=time.time(), colors=p["value"])
        except Exception:
            palette["t"] = time.time()          # don't retry on every request
    return palette["colors"]


GROUP_W = 150                         # world units across a family snapshot


def _members(lid, ids):
    """Positions of the living creatures of lineage `lid` among the object ids."""
    if not ids:
        return []
    r = _view_call("inspect_objects", {"ids": [str(i) for i in ids[:20]]})
    return [o["object"]["pos"] for o in (r or {}).get("objects", [])
            if (o.get("creature") or {}).get("lineageId") == lid and o.get("object", {}).get("pos")]


def _count_near(lid, area):
    text = _view_call("summarize_genomes", {"restrict_to_selection": False,
                                            "where": {"area": area, "lineage_ids": [lid]}})
    m = re.match(r"\s*([\d,]+) creatures?\b", text if isinstance(text, str) else "")
    return int(m.group(1).replace(",", "")) if m else 0


def creature_shot(lid):
    """A 480 x 360 picture of a group of the family `lid` on the map: (jpeg bytes, members in view), or None
    if none is alive. Looks at a few living members and centres on the one with the most relatives around
    it (one summarize_genomes per candidate, so about 8 requests)."""
    hit = creature_cache.get(lid)
    if hit and time.time() - hit[0] < CREATURE_CACHE_S:
        return hit[1]
    with lock:
        p = next((x for x in store.data.get("profiles", []) if x["id"] == lid), None)
    text = _view_call("summarize_genomes", {"restrict_to_selection": False, "where": {"lineage_ids": [lid]}})
    ids = profiles.parse_summary(text if isinstance(text, str) else "")["examples"] + ((p or {}).get("examples") or [])
    spots = _members(lid, list(dict.fromkeys(ids)))
    if not spots:
        return None
    best, best_n, h = spots[0], 1, GROUP_W * 0.75
    for x, y in spots[:8]:
        try:
            n = _count_near(lid, {"x1": x - GROUP_W / 2, "y1": y - h / 2, "x2": x + GROUP_W / 2, "y2": y + h / 2})
        except Exception:
            continue
        if n > best_n:
            best, best_n = (x, y), n
    r = _view_call("take_screenshot", {"center_x": best[0], "center_y": best[1], "visible_width": GROUP_W,
                                       "width": 480, "height": 360})
    for c in (r or {}).get("content", []):
        if c.get("type") == "image":
            out = (base64.b64decode(c["data"]), best_n)
            if len(creature_cache) > 60:
                creature_cache.clear()
            creature_cache[lid] = (time.time(), out)
            return out
    return None


def poller():
    alien, last_shot, last_diet = None, 0, 0
    last_profile = store.data.get("updated") or 0
    while True:
        try:
            if alien is None:
                alien = AlienMCP()
            s = alien.call("get_statistics")
            try:
                events_log.feed_stats(s.get("largest_lineages", []))
            except Exception as e:
                print("events (stats) failed:", repr(e)[:200], flush=True)
            ti = alien.call("get_time_info")
            row = {"t": time.time(), "time_step": s["time_step"], "tps": ti.get("tps") or 0,
                   "cells": s["cells"], "lineages": s["lineages"], "energy_particles": s["energy_particles"],
                   "solid_objects": s["solid_objects"], "total_energy": s["total_energy"]}
            d = None
            if time.time() - last_diet >= DIET_S:
                d, last_diet = diet(alien), time.time()
                row.update(d)
                try:
                    events_log.feed_groups(dict(row))
                except Exception as e:
                    print("events (groups) failed:", repr(e)[:200], flush=True)
            append_history(row)
            shot = None
            if time.time() - last_shot >= SHOT_S:
                shot, last_shot = screenshot(alien), time.time()
            with lock:
                state.update(connected=True, error=None, latest=row, lineages=s.get("largest_lineages", []),
                             real_time=ti.get("real_time"), running=ti.get("running"))
                if d:
                    state["diet"] = dict(d, t=row["t"])
                state["history"].append({k: row.get(k) for k in FIELDS})
                if shot:
                    state["shot"], state["shot_at"] = shot, time.time()
            if time.time() - last_profile >= PROFILE_S:
                last_profile = time.time()
                try:
                    found = profiles.collect(alien, s)
                    with lock:
                        store.update(found)
                    events_log.feed_profiles(found)
                except Exception as e:
                    print("profiles failed:", repr(e)[:200], flush=True)
        except Exception as e:
            alien = None
            with lock:
                state.update(connected=False, error=str(e)[:200])
        time.sleep(POLL_S)


def history(seconds):
    """Readings of the last `seconds` (all if None), averaged into at most MAX_POINTS buckets."""
    with lock:
        rows = state["history"]
        if seconds:
            start = time.time() - seconds
            lo = next((i for i, r in enumerate(rows) if r["t"] >= start), len(rows))
            rows = rows[lo:]
        else:
            rows = list(rows)
    if not rows:
        return [], 0
    span = max(rows[-1]["t"] - rows[0]["t"], 1)
    width = max(span / MAX_POINTS, POLL_S)
    out, bucket, key = [], [], None
    for r in rows:
        k = int((r["t"] - rows[0]["t"]) // width)
        if bucket and k != key:
            out.append(average(bucket))
            bucket = []
        bucket.append(r)
        key = k
    out.append(average(bucket))
    return out, width


def average(rows):
    p = {}
    for f in FIELDS:
        vals = [r[f] for r in rows if r.get(f) is not None]
        p[f] = sum(vals) / len(vals) if vals else None
    p["t"], p["time_step"] = rows[-1]["t"], rows[-1]["time_step"]
    return p


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body, ctype, code=200, headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                self.send(f.read(), "text/html; charset=utf-8")
        elif url.path == "/api/state":
            with lock:
                body = {k: state.get(k) for k in ("connected", "error", "latest", "diet", "lineages",
                                                   "real_time", "running", "shot_at", "zones")}
                h = state["history"]
                body["first_t"] = h[0]["t"] if h else None
                body["readings"] = len(h)
            body["bites"] = bite_log.public()
            body["energy"] = energy_log.data
            body["poll_s"], body["diet_s"], body["bite_s"], body["energy_s"] = POLL_S, DIET_S, BITE_S, ENERGY_S
            self.send(json.dumps(body).encode(), "application/json")
        elif url.path == "/api/history":
            r = parse_qs(url.query).get("range", ["21600"])[0]
            seconds = None if r == "all" else float(r)
            points, width = history(seconds)
            self.send(json.dumps({"points": points, "bucket_s": width}).encode(), "application/json")
        elif url.path == "/api/creatures":
            with lock:
                body = {"updated": store.data.get("updated"), "profiles": store.data.get("profiles", []),
                        "every_s": PROFILE_S}
            body["palette"] = get_palette()
            self.send(json.dumps(body).encode(), "application/json")
        elif url.path == "/api/view.jpg":
            q = parse_qs(url.query)
            try:
                img = view(float(q["cx"][0]), float(q["cy"][0]), float(q["w"][0]))
            except Exception as e:
                self.send(str(e)[:200].encode(), "text/plain", 502)
                return
            if img:
                self.send(img, "image/jpeg")
            else:
                self.send(b"no picture", "text/plain", 502)
        elif url.path == "/api/events":
            try:
                body = events_log.public()
            except Exception as e:
                self.send(str(e)[:200].encode(), "text/plain", 500)
                return
            self.send(json.dumps(body).encode(), "application/json")
        elif url.path == "/api/pressure":
            try:
                body = pressure.get()
            except Exception as e:
                self.send(str(e)[:200].encode(), "text/plain", 500)
                return
            self.send(json.dumps(body).encode(), "application/json")
        elif url.path == "/api/creature.jpg":
            try:
                q = parse_qs(url.query)
                if "fresh" in q:
                    creature_cache.pop(int(q["id"][0]), None)
                img = creature_shot(int(q["id"][0]))
            except Exception as e:
                self.send(str(e)[:200].encode(), "text/plain", 502)
                return
            if img:
                self.send(img[0], "image/jpeg", headers={"X-Members": str(img[1])})
            else:
                self.send(b"no living member found", "text/plain", 404)
        elif url.path == "/api/shot.jpg":
            with lock:
                shot = state["shot"]
            if shot:
                self.send(shot, "image/jpeg")
            else:
                self.send(b"no picture yet", "text/plain", 404)
        else:
            self.send(b"not found", "text/plain", 404)


def main():
    state["history"] = load_history()
    if os.path.exists(ZONES_FILE):
        try:
            with open(ZONES_FILE) as f:
                state["zones"] = json.load(f)
        except ValueError:
            pass
    threading.Thread(target=poller, daemon=True).start()
    threading.Thread(target=zone_worker, daemon=True).start()
    threading.Thread(target=bite_worker, daemon=True).start()
    threading.Thread(target=energy_worker, daemon=True).start()
    threading.Thread(target=events_worker, daemon=True).start()
    print(f"Dashboard on http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
