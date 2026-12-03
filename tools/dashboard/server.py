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

Zoom: /api/view.jpg?cx=..&cy=..&w=.. renders any part of the world on request (one picture per request).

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

PORT = 8770
POLL_S = 10
DIET_S = 60
PROFILE_S = 300                      # family profiles: about 30 requests every 5 minutes
store = profiles.Store(os.path.join(HERE, "profiles.json"))
SHOT_S = 30
MAX_POINTS = 500
HISTORY_FILE = os.path.join(HERE, "history.csv")
DIET = ["plants", "animals", "herbivores", "omnivores", "carnivores", "blind"]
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
            "blind": max(0, animals - with_sensor)}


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


def poller():
    alien, last_shot, last_diet = None, 0, 0
    last_profile = store.data.get("updated") or 0
    while True:
        try:
            if alien is None:
                alien = AlienMCP()
            s = alien.call("get_statistics")
            ti = alien.call("get_time_info")
            row = {"t": time.time(), "time_step": s["time_step"], "tps": ti.get("tps") or 0,
                   "cells": s["cells"], "lineages": s["lineages"], "energy_particles": s["energy_particles"],
                   "solid_objects": s["solid_objects"], "total_energy": s["total_energy"]}
            d = None
            if time.time() - last_diet >= DIET_S:
                d, last_diet = diet(alien), time.time()
                row.update(d)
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

    def send(self, body, ctype, code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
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
    print(f"Dashboard on http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
