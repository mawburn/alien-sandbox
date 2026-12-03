"""The 'Pebble': a small, fast food source that bounces off rocks and shoves things out of its way.

ALIEN moves the source and its 'Pebble push' layer along their velocity by itself. This module
only steps in at the rocks: it works out from the straight path how far away the next rock is,
asks ALIEN for the time step now and then (waiting less the closer the rock gets), and when the
hit is due it reflects the velocity (with a little random scatter) on both and puts the push
layer back on top of the source. Between bounces that is a handful of get_time_info calls.

Breathing: the push layer spins things around the Pebble and alternates between drawing them in
(INHALE_S, spiral drift IN_DRIFT) and spitting them out (EXHALE_S, OUT_DRIFT): one set_parameters
per switch. The layer is clockwise, where a positive drift pulls inward. Stopping leaves it inhaling.

Used by wanderer.py (call Pebble.tick from its loop). Rock shapes come from drifter.Rocks.
"""
import math
import random

from rocks import W, H

NAME, PUSH = "Pebble", "Pebble push"
RADIUS = 11.25         # disc of the source
SCATTER_DEG = 20       # random change of direction on each bounce
LOOK_AHEAD = 2500      # how far along the path to look for the next rock
MARCH = 4              # step size of that search
LEAD_S = 0.6           # bounce when the hit is less than this far away (real time)
MAX_WAIT_S = 60
IN_DRIFT, OUT_DRIFT = 85, -85     # clockwise radial: + pulls inward, - pushes out; near 90 = little spin
INHALE_S, EXHALE_S = 6, 3


class Pebble:
    def __init__(self, rocks, log):
        self.rocks, self.log = rocks, log
        self.base = self.v = self.step0 = self.target = None
        self.due = 0.0           # wall-clock time of the next check
        self.push_loc = None
        self.inhaling, self.breath_due = True, 0.0

    # --- path -----------------------------------------------------------------------------
    def _plan(self):
        """Time step at which the disc first touches a rock, or a re-check step if none is near."""
        speed = math.hypot(*self.v)
        if speed == 0:
            self.target = None
            return
        ux, uy = self.v[0] / speed, self.v[1] / speed
        x, y = self.base
        d, nx, ny = self.rocks.nearest(x % W, y % H)
        if d < RADIUS and ux * nx + uy * ny < 0:             # already touching and heading in
            self.target = (self.step0, True)
            return
        dist = 0.0
        while dist < LOOK_AHEAD and self.rocks.nearest((x + ux * dist) % W, (y + uy * dist) % H)[0] < RADIUS:
            dist += MARCH                                    # just bounced: move clear of that rock first
        while dist < LOOK_AHEAD:
            if self.rocks.nearest((x + ux * dist) % W, (y + uy * dist) % H)[0] < RADIUS:
                break
            dist += MARCH
        self.target = (self.step0 + dist / speed, dist < LOOK_AHEAD)

    def _sync(self, alien, locs, step):
        lead = locs[NAME]
        self.push_loc = locs[PUSH]["location"] if PUSH in locs else None
        self.base, self.v, self.step0 = list(lead["position"]), list(lead["velocity"]), step
        self._plan()

    # --- bounce ---------------------------------------------------------------------------
    def _bounce(self, alien, step):
        locs = {l.get("name"): l for l in alien.call("list_locations")["locations"]}
        lead = locs[NAME]
        x, y = lead["position"]
        vx, vy = lead["velocity"]
        speed = math.hypot(vx, vy)
        d, nx, ny = self.rocks.nearest(x % W, y % H)
        towards = vx * nx + vy * ny
        changes = []
        if towards < 0 and d < RADIUS + speed * 2000:        # heading into the rock just ahead
            vx, vy = vx - 2 * towards * nx, vy - 2 * towards * ny
            turn = math.radians(random.uniform(-SCATTER_DEG, SCATTER_DEG))
            vx, vy = vx * math.cos(turn) - vy * math.sin(turn), vx * math.sin(turn) + vy * math.cos(turn)
            if vx * nx + vy * ny <= 0:                       # the scatter must not turn it back in
                vx, vy = nx, ny
            k = speed / math.hypot(vx, vy)
            v = [round(vx * k, 5), round(vy * k, 5)]
            changes.append({"path": "Location.Velocity (x,y)", "location": lead["location"], "value": v})
            lead["velocity"] = v
            self.log(f"pebble bounce at ({x % W:.0f}, {y % H:.0f}), gap {d:.0f} -> velocity {v}")
        if PUSH in locs:
            changes += [{"path": "Location.Velocity (x,y)", "location": locs[PUSH]["location"], "value": lead["velocity"]},
                        {"path": "Location.Position (x,y)", "location": locs[PUSH]["location"], "value": [x, y]}]
        if changes:
            alien.call("set_parameters", {"changes": changes})
        self._sync(alien, locs, step)

    # --- called from the main loop ---------------------------------------------------------
    def breathe(self, alien, now, inhale=None):
        if self.push_loc is None:
            return
        self.inhaling = (not self.inhaling) if inhale is None else inhale
        alien.call("set_parameters", {"changes": [{"path": "Force field.Field type.Radial.Drift angle",
                                                   "location": self.push_loc,
                                                   "value": IN_DRIFT if self.inhaling else OUT_DRIFT}]})
        self.breath_due = now + (INHALE_S if self.inhaling else EXHALE_S)

    def tick(self, alien, now):
        """Does whatever is due; returns the wall-clock time it wants to be called again."""
        if self.push_loc is not None and now >= self.breath_due:
            self.breathe(alien, now)
        due = self._move(alien, now)
        return min(due, self.breath_due) if self.push_loc is not None else due

    def _move(self, alien, now):
        if now < self.due:
            return self.due
        t = alien.call("get_time_info")
        step, tps = t["time_step"], t.get("tps") or 0
        if self.target is None:
            locs = {l.get("name"): l for l in alien.call("list_locations")["locations"]}
            if NAME not in locs:
                self.due = now + MAX_WAIT_S
                return self.due
            self._sync(alien, locs, step)
        if not t.get("running") or tps < 1 or self.target is None:
            self.due = now + 10
            return self.due
        target, is_rock = self.target
        left_s = (target - step) / tps
        if left_s <= LEAD_S:
            if is_rock:
                self._bounce(alien, step)
            else:                                            # open water ahead: look further
                self.target = None
            self.due = now + 0.5
        else:
            self.due = now + min(MAX_WAIT_S, max(0.3, (left_s - LEAD_S / 2) * 0.6))
        return self.due
