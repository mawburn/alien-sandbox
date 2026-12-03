"""Booms and die-offs: a log of explosion and extinction events, for families and for whole groups.

Families (lineages):
- boom: a family grows to at least BOOM_MIN creatures and to at least BOOM_X times what it had within the
  last BOOM_WINDOW_S, or a young family (ever born < YOUNG_X x alive) turns up already that big;
- collapse: a family that had at least WATCH_MIN creatures falls to COLLAPSE_LEFT of its peak or less within
  COLLAPSE_WINDOW_S of that peak;
- extinct: a family that once had at least WATCH_MIN creatures is counted at 0.
Groups (plants, animals, each diet, the seeded colours, from the diet counts every DIET_S):
- crash: falls to half or less of its highest value of the last GROUP_WINDOW_S, from at least GROUP_MIN;
- group_boom: doubles within GROUP_WINDOW_S to at least GROUP_MIN.
Groups are judged on a running median (GROUP_SMOOTH readings), with a cooldown between episodes, because
plant numbers swing wildly minute to minute.
One event per episode: an open episode only updates its event (peak, end value, duration) until it settles.

Where the counts come from:
- get_statistics' top 10 families, which the dashboard poller reads every POLL_S anyway (feed_stats, free);
- the family profiles every 5 minutes (feed_profiles, free): names, kinds, colours and a few more families;
- families followed after they drop out of the top 10: one summarize_genomes count per family every CHECK_S,
  at most MAX_WATCH families (check_watched, run by its own worker thread), so at most about
  MAX_WATCH / CHECK_S * 60 = ~8 short requests a minute, usually far fewer.
Everything is kept in events.json. On the very first start the log is backfilled from profiles.json and
history.csv; those events are marked "backfilled".
"""
import csv
import json
import os
import re
import threading
import time

WATCH_MIN = 200            # families this big are followed, and can collapse or go extinct
BOOM_MIN, BOOM_X, BOOM_WINDOW_S = 200, 3.0, 3600
YOUNG_X = 5                # "new" family: ever born less than this many times the living count
COLLAPSE_LEFT, COLLAPSE_WINDOW_S = 0.2, 2 * 3600
RECOVER = 0.5              # a collapse episode ends when the family is back to this share of its peak
FAMILY_COOLDOWN_S = 3 * 3600   # no new boom (or collapse) for a family this soon after its last one ended
SMALL, SMALL_S = 50, 2 * 3600   # below SMALL for SMALL_S: stop following (it isn't extinct, just small)
GROUP_MIN, GROUP_WINDOW_S = 100, 3600
GROUP_SMOOTH = 10          # groups are judged on the median of their last 10 readings (~10 min): plants
                           # alone swing 12k <-> 28k from one minute to the next
GROUP_COOLDOWN_S = 2 * 3600   # no new event of the same type for a group this soon after the last ended
GROUPS = {"plants": "Plants", "animals": "Animals", "herbivores": "Herbivores", "omnivores": "Omnivores",
          "carnivores": "Carnivores", "blind": "Eyeless biters", "red_hunters": "Red hunters",
          "pink_herbivores": "Pink herbivores", "yellow_omnivores": "Colour-5 omnivores",
          "blue_omnivores": "Blue omnivores"}
SAMPLE_S = 60              # keep at most one count a minute per family
KEEP_S = 48 * 3600         # count history kept per family / group
EVENTS_KEEP_S = 30 * 86400
OUT_S = 7 * 86400
OUT_POINTS = 300
MAX_WATCH, CHECK_S = 25, 180
SAVE_S = 60


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def _thin(pts, n=OUT_POINTS):
    if len(pts) <= n:
        return pts
    step = len(pts) / n
    return [pts[int(i * step)] for i in range(n - 1)] + [pts[-1]]


def _dur(s):
    s = max(0, s or 0)
    if s < 3600:
        return f"{max(1, round(s / 60))} min"
    if s < 2 * 86400:
        return f"{s / 3600:.1f} h".replace(".0 h", " h")
    return f"{s / 86400:.1f} days".replace(".0 days", " days")


class Events:
    def __init__(self, path, history_path, store):
        self.path, self.history_path, self.store = path, history_path, store
        self.lock = threading.Lock()
        self.saved = 0
        self.data = None
        if os.path.exists(path):
            try:
                with open(path) as f:
                    self.data = json.load(f)
            except ValueError:
                self.data = None
        if not self.data:
            self.data = {"since": time.time(), "events": [], "families": {}, "groups": {}}
            self._backfill()
            self._save(force=True)

    # ---------- feeding ----------
    def feed_stats(self, largest, now=None):
        """get_statistics' largest_lineages, every poll."""
        now = now or time.time()
        with self.lock:
            for l in largest or []:
                lid, n = str(l["lineage_id"]), int(l.get("creatures") or 0)
                f = self.data["families"].get(lid)
                if f is None:
                    if n < WATCH_MIN:
                        continue
                    f = self._family(lid, now)
                    young = l.get("created_creatures") is not None and l["created_creatures"] < YOUNG_X * n
                    if young and now - self.data["since"] > BOOM_WINDOW_S:   # not just "was big when we started"
                        self._event(now, "boom", "family", lid, None, n, n, 0,
                                    f"{{name}} appeared with {n:,} creatures (a new family)", open_key="boom")
                if not f.get("kind") and l.get("average_genome_nodes") is not None:
                    # not profiled: a one-node genome is a plant here, anything bigger an animal (best guess)
                    f["kind"] = "Plant" if l["average_genome_nodes"] <= 1.05 else "Animal"
                self._sample(lid, f, n, now)
            self._save()

    def feed_profiles(self, profs, now=None):
        """The family profiles, every 5 min: names, kinds, colours, and counts."""
        now = now or time.time()
        with self.lock:
            for p in profs or []:
                lid = str(p["id"])
                f = self.data["families"].get(lid)
                if f is None and p.get("creatures", 0) >= WATCH_MIN:
                    f = self._family(lid, now)
                if f is None:
                    continue
                f["name"] = p.get("name") or f.get("name")
                f["kind"] = p.get("kind") or f.get("kind")
                cols = p.get("colors") or {}
                if cols:
                    f["color"] = int(max(cols.items(), key=lambda x: x[1])[0])
                self._sample(lid, f, int(p.get("creatures") or 0), now)
            self._save()

    def feed_groups(self, row, now=None):
        """One diet reading (a history.csv row as a dict with t and the group columns)."""
        now = row.get("t") or now or time.time()
        with self.lock:
            for key in GROUPS:
                v = _num(row.get(key))
                if v is not None:
                    self._group_sample(key, max(0, int(v)), now)
            self._save()

    def check_watched(self, alien, now=None):
        """Count followed families that the top-10 list hasn't shown lately (one request each)."""
        now = now or time.time()
        with self.lock:
            due = [(lid, f) for lid, f in self.data["families"].items()
                   if f.get("watch") and now - f.get("seen", 0) >= CHECK_S]
            due.sort(key=lambda x: x[1].get("seen", 0))
            due = due[:MAX_WATCH]
        for lid, f in due:
            text = alien.call("summarize_genomes", {"restrict_to_selection": False,
                                                    "where": {"lineage_ids": [int(lid)]}})
            text = text if isinstance(text, str) else ""
            m = re.match(r"\s*([\d,]+) creatures?\b", text)
            if m:
                n = int(m.group(1).replace(",", ""))
            elif text.lstrip().lower().startswith(("no ", "0 ")) or "match" in text.lower():
                n = 0
            else:
                continue
            with self.lock:
                self._sample(lid, f, n, time.time(), force=True)
        with self.lock:
            self._save()

    # ---------- detection ----------
    def _family(self, lid, now):
        f = {"name": None, "kind": None, "color": None, "hist": [], "peak": 0, "peak_t": now,
             "first_t": now, "seen": 0, "watch": True, "open": {}}
        self.data["families"][lid] = f
        self._limit_watch()
        return f

    def _limit_watch(self):
        w = [(lid, f) for lid, f in self.data["families"].items() if f.get("watch")]
        if len(w) > MAX_WATCH:
            w.sort(key=lambda x: (x[1].get("hist") or [[0, 0]])[-1][1])        # smallest now first
            for lid, f in w[:len(w) - MAX_WATCH]:
                f["watch"] = False

    def _sample(self, lid, f, n, now, force=False, backfill=False):
        f["seen"] = now
        h = f["hist"]
        if h and not force and now - h[-1][0] < SAMPLE_S:
            if n == h[-1][1]:
                return
            h[-1] = [round(now), n]
        else:
            h.append([round(now), n])
        while h and h[0][0] < now - KEEP_S:
            h.pop(0)
        if f.get("extinct") and n > 0:
            f["extinct"] = False                      # a count of 0 was wrong, or it came back
        self._detect_family(lid, f, n, now, backfill)

    def _detect_family(self, lid, f, n, now, backfill):
        op = f.setdefault("open", {})
        if n >= f.get("peak", 0) or now - f.get("peak_t", now) > KEEP_S:
            f["peak"], f["peak_t"] = n, now
        # boom
        b = op.get("boom")
        if b:
            ev = self._find(b)
            if ev and n > ev["peak"]:
                ev["peak"], ev["to"], ev["duration_s"] = n, n, round(now - ev["start_t"])
                ev["text"] = f"{{name}} grew from {ev['from']:,} to {n:,} in {_dur(ev['duration_s'])}"
                ev["last_peak_t"] = now
            if not ev or n < 0.5 * ev["peak"] or now - ev.get("last_peak_t", ev["t"]) > BOOM_WINDOW_S:
                op.pop("boom", None)
                f["boom_end"] = now
        elif n >= BOOM_MIN and now - f.get("boom_end", 0) > FAMILY_COOLDOWN_S:
            win = [p for p in f["hist"] if p[0] >= now - BOOM_WINDOW_S]
            if win and now - f["hist"][0][0] >= 600:                      # need some history to compare
                lo_t, lo = min(win, key=lambda p: p[1])
                if lo_t < now and n >= BOOM_X * max(lo, 1):
                    self._event(now, "boom", "family", lid, lo, n, n, now - lo_t,
                                f"{{name}} grew from {lo:,} to {n:,} in {_dur(now - lo_t)}",
                                open_key="boom", f=f, backfill=backfill, start_t=lo_t)
        # collapse
        c = op.get("collapse")
        if c:
            ev = self._find(c)
            if ev and n < ev["to"]:
                ev["to"], ev["duration_s"] = n, round(now - ev["start_t"])
                ev["text"] = f"{{name}} collapsed from {ev['peak']:,} to {n:,} in {_dur(ev['duration_s'])}"
            if not ev or n >= RECOVER * ev["peak"]:
                op.pop("collapse", None)
                f["peak"], f["peak_t"] = n, now
                f["collapse_end"] = now
        elif now - f.get("collapse_end", 0) > FAMILY_COOLDOWN_S and f["peak"] >= WATCH_MIN and n <= COLLAPSE_LEFT * f["peak"] and now - f["peak_t"] <= COLLAPSE_WINDOW_S and n > 0:
            self._event(now, "collapse", "family", lid, f["peak"], n, f["peak"], now - f["peak_t"],
                        f"{{name}} collapsed from {f['peak']:,} to {n:,} in {_dur(now - f['peak_t'])}",
                        open_key="collapse", f=f, backfill=backfill, start_t=f["peak_t"])
        # extinct
        if n == 0 and not f.get("extinct") and max([p[1] for p in f["hist"]] + [f["peak"]]) >= WATCH_MIN:
            f["extinct"], f["watch"] = True, False
            alive = [p for p in f["hist"] if p[1] > 0]
            last_alive = alive[-1][0] if alive else now
            t = last_alive if now - last_alive > CHECK_S * 2 else now     # long unseen: when it was last seen
            top = max(p[1] for p in f["hist"])
            lasted = t - f["first_t"] if len(alive) >= 2 else None       # seen once: how long it lived is unknown
            if t != now:
                text = (f"{{name}} died out; last seen {time.strftime('%H:%M', time.localtime(t))} with "
                        f"{alive[-1][1]:,} (peak {top:,})" if alive else f"{{name}} died out (peak {top:,})")
            else:
                text = f"{{name}} died out (peak {top:,})"
            if lasted:
                text += f", {_dur(lasted)} after it was first seen"
            self._event(t, "extinct", "family", lid, alive[-1][1] if alive else None, 0, top, lasted or 0,
                        text, f=f, backfill=backfill, approx=t != now)
            for k in ("boom", "collapse"):
                op.pop(k, None)
        # stop following small families
        if n < SMALL and f.get("watch"):
            f.setdefault("small_t", now)
            if now - f["small_t"] > SMALL_S:
                f["watch"] = False
        else:
            f.pop("small_t", None)

    def _group_sample(self, key, v, t, backfill=False):
        g = self.data["groups"].setdefault(key, {"hist": [], "open": {}})
        h = g["hist"]
        if h and t <= h[-1][0]:
            return
        raw = g.setdefault("raw", [])
        raw.append(v)
        del raw[:-GROUP_SMOOTH]
        v = sorted(raw)[len(raw) // 2]
        h.append([round(t), v])
        while h and h[0][0] < t - KEEP_S:
            h.pop(0)
        win = [p for p in h if p[0] >= t - GROUP_WINDOW_S]
        hi_t, hi = max(win, key=lambda p: p[1])
        lo_t, lo = min(win, key=lambda p: p[1])
        name = GROUPS[key]
        op = g["open"]
        c = op.get("crash")
        if c:
            ev = self._find(c)
            if ev and v < ev["to"]:
                ev["to"], ev["duration_s"] = v, round(t - ev["start_t"])
                ev["text"] = f"{name} crashed from {ev['from']:,} to {v:,} in {_dur(ev['duration_s'])}"
            if not ev or v >= 0.8 * ev["from"] or t - ev["start_t"] > 3 * GROUP_WINDOW_S:
                op.pop("crash", None)
                g["crash_end"] = t
        elif hi >= GROUP_MIN and v <= 0.5 * hi and hi_t < t and t - g.get("crash_end", 0) > GROUP_COOLDOWN_S:
            self._event(t, "crash", "group", key, hi, v, hi, t - hi_t,
                        f"{name} crashed from {hi:,} to {v:,} in {_dur(t - hi_t)}",
                        open_key="crash", g=g, backfill=backfill, start_t=hi_t, name=name)
        b = op.get("group_boom")
        if b:
            ev = self._find(b)
            if ev and v > ev["peak"]:
                ev["peak"], ev["to"], ev["duration_s"], ev["last_peak_t"] = v, v, round(t - ev["start_t"]), t
                ev["text"] = f"{name} boomed from {ev['from']:,} to {v:,} in {_dur(ev['duration_s'])}"
            if not ev or v < 0.9 * ev["peak"] or t - ev.get("last_peak_t", ev["t"]) > GROUP_WINDOW_S:
                op.pop("group_boom", None)
                g["boom_end"] = t
        elif v >= GROUP_MIN and v >= 2 * max(lo, 1) and lo_t < t and t - g.get("boom_end", 0) > GROUP_COOLDOWN_S:
            self._event(t, "group_boom", "group", key, lo, v, v, t - lo_t,
                        f"{name} boomed from {lo:,} to {v:,} in {_dur(t - lo_t)}",
                        open_key="group_boom", g=g, backfill=backfill, start_t=lo_t, name=name)

    def _event(self, t, typ, scope, ident, frm, to, peak, dur, text, open_key=None, f=None, g=None,
               backfill=False, start_t=None, name=None, approx=False):
        ev = {"key": f"{typ}:{ident}:{round(t)}", "t": round(t), "start_t": round(start_t if start_t is not None else t),
              "type": typ, "scope": scope, "id": ident, "name": name, "kind": None, "color": None,
              "from": frm, "to": to, "peak": peak, "duration_s": round(dur or 0), "text": text}
        if backfill:
            ev["backfilled"] = True
        if approx:
            ev["approximate_time"] = True
        self.data["events"].append(ev)
        if open_key:
            (f if f is not None else g if g is not None else self.data["families"][ident]).setdefault("open", {})[open_key] = ev["key"]
        return ev

    def _find(self, key):
        for ev in reversed(self.data["events"]):
            if ev["key"] == key:
                return ev
        return None

    # ---------- backfill ----------
    def _backfill(self):
        """Replay what is already on disk: the profiled families' counts and the diet rows."""
        samples = []
        pj = getattr(self.store, "data", None) or {}
        names = {str(p["id"]): p for p in pj.get("profiles", [])}
        for lid, rec in (pj.get("lineages") or {}).items():
            for h in rec.get("history", []):
                samples.append((h[0], "f", lid, int(h[1])))
        try:
            with open(self.history_path, newline="") as fh:
                for r in csv.DictReader(fh):
                    t = _num(r.get("t"))
                    if t is None or _num(r.get("animals")) is None:
                        continue
                    for key in GROUPS:
                        v = _num(r.get(key))
                        if v is not None:
                            samples.append((t, "g", key, max(0, int(v))))
        except OSError:
            pass
        samples.sort(key=lambda s: s[0])
        if samples:
            self.data["since"] = samples[0][0]
        last_seen = {}
        for t, kind, ident, v in samples:
            if kind == "g":
                self._group_sample(ident, v, t, backfill=True)
                continue
            f = self.data["families"].get(ident)
            if f is None:
                if v < WATCH_MIN:
                    continue
                f = {"name": None, "kind": None, "color": None, "hist": [], "peak": 0, "peak_t": t,
                     "first_t": t, "seen": 0, "watch": False, "open": {}}
                self.data["families"][ident] = f
            self._sample(ident, f, v, t, force=True, backfill=True)
            last_seen[ident] = t
        now = time.time()
        # follow up on big families the profiles lost track of lately: are they extinct or just smaller?
        recent = [(lid, t) for lid, t in last_seen.items()
                  if now - t < KEEP_S and self.data["families"][lid]["peak"] >= WATCH_MIN]
        recent.sort(key=lambda x: -x[1])
        for lid, _ in recent[:MAX_WATCH]:
            self.data["families"][lid]["watch"] = True
            self.data["families"][lid]["seen"] = 0
        for lid, f in self.data["families"].items():
            p = names.get(lid)
            first = ((pj.get("lineages") or {}).get(lid) or {}).get("first") or {}
            if not f.get("kind") and first.get("parts_per_creature"):
                # profiled once but not now: no biting cell means a plant
                f["kind"] = "Animal" if first["parts_per_creature"].get("attacker") else "Plant"
            if p:
                f["name"], f["kind"] = p.get("name"), p.get("kind")
                cols = p.get("colors") or {}
                if cols:
                    f["color"] = int(max(cols.items(), key=lambda x: x[1])[0])

    # ---------- output ----------
    def _save(self, force=False):
        if not force and time.time() - self.saved < SAVE_S:
            return
        self.saved = time.time()
        cut = time.time() - EVENTS_KEEP_S
        self.data["events"] = [e for e in self.data["events"] if e["t"] >= cut]
        # forget families that are long gone and have no events left
        evented = {e["id"] for e in self.data["events"] if e["scope"] == "family"}
        self.data["families"] = {lid: f for lid, f in self.data["families"].items()
                                 if f.get("watch") or lid in evented or (f["hist"] and f["hist"][-1][0] > cut)}
        tmp = self.path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(self.data, fh)
        os.replace(tmp, self.path)

    def _profile_names(self):
        try:
            return {str(p["id"]): p for p in self.store.data.get("profiles", [])}
        except Exception:
            return {}

    def public(self):
        now = time.time()
        profs = self._profile_names()
        with self.lock:
            fams = self.data["families"]

            def meta(lid):
                f, p = fams.get(lid) or {}, profs.get(lid) or {}
                name = p.get("name") or f.get("name")
                return (f"{name} #{lid}" if name else f"Family #{lid}"), p.get("kind") or f.get("kind"), f.get("color")

            events = []
            for e in sorted(self.data["events"], key=lambda e: -e["t"]):
                if e["t"] < now - OUT_S:
                    break
                o = {k: v for k, v in e.items() if k not in ("key", "last_peak_t")}
                if e["scope"] == "family":
                    o["name"], o["kind"], o["color"] = meta(e["id"])
                o["text"] = o["text"].replace("{name}", o["name"] or "")
                events.append(o)
            watched = []
            for lid, f in fams.items():
                if not (f.get("watch") or f.get("extinct")) or not f["hist"]:
                    continue
                n = f["hist"][-1][1]
                ago = [p for p in f["hist"] if p[0] <= now - 1800]
                before = ago[-1][1] if ago else f["hist"][0][1]
                status = ("extinct" if f.get("extinct") else "growing" if n > 1.2 * before
                          else "shrinking" if n < 0.8 * before else "steady")
                if f.get("extinct") and f["hist"][-1][0] < now - OUT_S:
                    continue
                peak_t, peak = max(f["hist"], key=lambda p: p[1])
                watched.append({"id": lid, "name": meta(lid)[0], "kind": meta(lid)[1], "color": f.get("color"),
                                "creatures": n, "peak": peak, "peak_t": peak_t, "status": status,
                                "following": bool(f.get("watch"))})
            watched.sort(key=lambda w: (w["status"] == "extinct", -w["creatures"]))
            want = {w["id"] for w in watched} | {e["id"] for e in events if e["scope"] == "family"}
            families = {lid: _thin(fams[lid]["hist"]) for lid in want if lid in fams}
            groups = {k: _thin(g["hist"]) for k, g in self.data["groups"].items()}
            return {"t": now, "since": self.data.get("since"), "events": events, "watched": watched,
                    "families": families, "groups": groups, "group_names": GROUPS}
