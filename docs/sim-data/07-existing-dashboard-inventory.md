# 07. Inventory of the existing dashboard

Everything the current dashboard in `tools/dashboard/` does: what it asks ALIEN, how often, what it
derives, what it stores, what it serves, and what the page draws. The purpose is that the redesign
loses nothing by accident and inherits no wrong assumption by accident.

Scope: `tools/dashboard/server.py` (565 lines), `profiles.py` (210), `bites.py` (188), `energy.py`
(181), `pressure.py` (228), `events.py` (450), `index.html` (1,694), `archive/index.before-redesign.html`
(676), `tools/alien_mcp.py` (69), `docs/STITCH_PROMPT.md`.

Not in scope here (see siblings): the MCP tool payloads themselves (`01-read-surface.md`), the object
model (`02-object-model.md`), signal channels and what cells do (`03-cell-behaviour-and-signals.md`),
statistics and lineages (`04-statistics-time-and-lineages.md`), parameters and world
(`05-parameters-locations-and-world.md`), genome queries and the `summarize_genomes` text format
(`06-genome-queries.md`), the clean catalog of derived metrics (`08-derived-metrics.md`), request costs
(`09-limits-and-costs.md`).

Evidence tags: `[dashboard: file:function]` (line numbers given where useful), `[schema]` =
`docs/web-client/alien-mcp-tools.json`, `[sample: file]` = `docs/web-client/samples/file`,
`[src: path:line]` = ALIEN source at tag `v5.0.0-beta.6`, `[live]` = read from the running ALIEN with a
read-only tool on 2026-12-03, `[data: file]` = a data file written by a running copy of this dashboard
(the files are git-ignored; shapes were checked against one real set). Confidence: VERIFIED, INFERRED,
UNKNOWN.

---

## 1. Architecture

```
ALIEN MCP server (http://127.0.0.1:8765/mcp)
      ^  JSON-RPC over HTTP POST, one request at a time per connection
      |
tools/dashboard/server.py  (one Python process, standard library only)
  |- thread poller         -> state{}, history.csv, profiles.json, events.json (via feed_*)
  |- thread zone_worker    -> zones.json
  |- thread bite_worker    -> bites.json
  |- thread energy_worker  -> energy.json
  |- thread events_worker  -> events.json
  |- on-demand connection  (shared by /api/view.jpg, /api/creature.jpg, palette), guarded by view_lock
  `- ThreadingHTTPServer 127.0.0.1:8770
        ^  fetch(), polling only (no websocket, no SSE)
        |
tools/dashboard/index.html  (one static page, inline CSS + JS, no build step, no JS libraries)
```

- Each worker thread opens its **own** `AlienMCP` session, so up to **6 MCP sessions** exist at once
  (5 workers + the on-demand one). On any exception a worker drops its connection (`alien = None`) and
  reconnects on its next cycle. [dashboard: server.py:poller/zone_worker/bite_worker/energy_worker/events_worker/_view_call] VERIFIED
- The MCP client is `tools/alien_mcp.py:AlienMCP`: `initialize` with `protocolVersion "2025-03-26"`,
  `clientInfo {"name": "comet-driver", "version": "1.0"}`, then `notifications/initialized`. HTTP timeout
  **10 s** per request. `call(tool, args)` joins all `text` content parts and `json.loads` them, falling
  back to the raw string (this is how `summarize_genomes` text arrives). `isError` raises. Images are
  fetched with `_rpc("tools/call", ...)` directly and read from `content[].type == "image"`, base64 in
  `data`. [dashboard: alien_mcp.py] VERIFIED
- Every worker **sleeps after its work**, so a period is `work time + interval`, not `interval`.
  Example: bite scan measured 206.3 s, so scans start about every 386 s, not every 180 s.
  [data: bites.json `scan.seconds`] VERIFIED
- All timestamps called `t` are **wall-clock Unix seconds of the dashboard machine** (`time.time()`),
  as floats unless rounded. `time_step` is the simulation's own clock. VERIFIED
- The page never talks to ALIEN. Extra browser tabs cost ALIEN nothing except zoom views and family
  snapshots, which are rendered on request. VERIFIED
- The dashboard is not read-only towards ALIEN: `find_objects` replaces ALIEN's selection (per the
  dashboard's own docstrings) and both scans then call `clear_selection`. So a running dashboard
  wipes whatever the user selected in ALIEN's GUI every few minutes.
  [dashboard: bites.py:scan, energy.py:Energy.scan] VERIFIED (that it calls them); the selection side effect of
  `find_objects` is the dashboard authors' claim, see `01-read-surface.md`.

### MCP tools used (9 of 76)

| Tool | Used by | Arguments used |
|---|---|---|
| `get_statistics` | poller (every poll); energy scan (`max_lineages: 0`) | none / `max_lineages` |
| `get_time_info` | poller | none |
| `take_screenshot` | poller, `/api/view.jpg`, `/api/creature.jpg` | `center_x, center_y, visible_width, width, height` (format left at default jpeg) |
| `summarize_genomes` | diet, zones, profiles, events watch, family snapshot | `restrict_to_selection: false` always; `where.{has_node, min_cells, cell_colors, area, lineage_ids}`; `fields`; `count_per_creature` |
| `get_genome` | profiles | `object_id` |
| `find_objects` | bite scan, energy scan | `x, y, radius, max_results: 500` |
| `inspect_objects` | bite scan (`complete: true` for attackers), energy scan, family snapshot | `ids` (max 20), `complete` |
| `clear_selection` | end of bite scan and energy scan | `{}` |
| `get_parameters` | palette | `group: "Visualization"` |

Never used: `get_simulation_info` (world size and palette are available there in one call [live]),
`list_locations`, `get_parameters` for any simulation group, `get_json_format`, `read_documentation`,
`get_selection`, and every write tool except `clear_selection`.

---

## 2. Constants

All in one place. Changing any of these changes stored data or what the page claims in its text.

### server.py

| Constant | Value | Meaning |
|---|---|---|
| `PORT` | 8770 | HTTP port, bound to 127.0.0.1 |
| `POLL_S` | 10 | sleep between polls |
| `DIET_S` | 60 | min seconds between diet counts |
| `PROFILE_S` | 300 | min seconds between family profile rounds |
| `SHOT_S` | 30 | min seconds between whole-world pictures |
| `MAX_POINTS` | 500 | max buckets returned by `/api/history` |
| `DIET` | `plants, animals, herbivores, omnivores, carnivores, blind, red_hunters, pink_herbivores, yellow_omnivores, blue_omnivores` | diet columns of history.csv |
| `SEEDED` | `{red_hunters: 3, pink_herbivores: 4, yellow_omnivores: 5, blue_omnivores: 0}` | seeded animal kinds, by **cell colour index** |
| `FIELDS` | `t, time_step, tps, cells, lineages, energy_particles, solid_objects, total_energy` + `DIET` | history.csv header, 18 columns |
| `PLANT_BIT` | 128 (= `1 << 7`) | plants are colour 7 |
| `SENSOR_COLORS` | `"cellType.sensor.mode.*.restrictToColors"` | genome node path used in filters |
| `SEES_PLANTS` | all `v` in 1..1023 with bit 128 set (512 values) | passed as an `in` list |
| `SEES_ANIMALS` | all `v` in 1..1023 with any bit other than 128 set (1,022 values: all but 128) | passed as an `in` list |
| `WORLD_W, WORLD_H` | 6800, 5280 | world size, hard-coded |
| `ZONE_S` | 300 | sleep between zone counts |
| `ZONE_COLS, ZONE_ROWS` | 8, 6 | zone grid, so a zone is 850 x 880 |
| `BITE_S` | 180 | sleep between bite scans |
| `ENERGY_S` | 600 | sleep between energy scans |
| view cache TTL | 8 s, max 40 entries (then cleared entirely) | `/api/view.jpg` |
| `CREATURE_CACHE_S` | 60, max 60 entries | `/api/creature.jpg` |
| `PALETTE_S` | 60 | palette refresh |
| `GROUP_W` | 150 | world units across a family snapshot (height 112.5) |
| screenshot size | 1024 x 795 (world and zoom), 480 x 360 (family) | 1024/795 = 6800/5280 |
| startup delays | bites 20 s; events 45 s; energy `max(90, 600 - age of last scan)`; zones `clamp(300 - age of last count, 0, 300)` | |

### profiles.py

| Constant | Value |
|---|---|
| `KINDS` | 8 display groups over 24 mutation-rate names (table in 4.3) |
| `FIXED_FIELDS` | node `cellType.sensor.mode.*.restrictToColors`, node `cellType.muscle.mode`, node `constructor.autoTriggerInterval` |
| `PLANT_BIT` | 128 |
| `MOVES` | `directMovement -> "swims straight at things"`, `manualCrawling/autoCrawling -> "crawls"`, `manualBending/autoBending -> "wriggles"`; any other mode name is shown raw |
| variants fetched | 3 per animal family, 1 per plant family |
| examples kept | first 20 cell ids |
| per-lineage history cap | 2,000 points |
| rare-part threshold | share < 0.5 |
| classify thresholds | share of creatures > 0.5 |

### bites.py

| Constant | Value | Meaning |
|---|---|---|
| `PLANT_COLOR` | 7 | victim cell colour that makes a bite a plant bite |
| `REACH` | 3.0 | max attacker-to-victim distance (comment: "attack radius 2, plus a little") |
| `RECENT_S` | 3600 | how long bite positions are kept |
| `LOG_S` | 7 x 86400 | per-family per-scan bite log retention |
| grid | 100-unit pitch, search radius 71; dense fallback 4 searches of radius 36 at offsets of 25 | |
| victim search radius | 8 | |
| triggered threshold | `abs(signals[0]) >= 0.1` | |
| landed threshold | `signals[2] > 0` | |
| energy factor | `signals[2] * 10` | |
| caps | `recent` 3,000 entries; `history` 5,000 scans | |

### energy.py

| Constant | Value | Meaning |
|---|---|---|
| `WORLD_W, WORLD_H` | 6800, 5280 | second hard-coded copy |
| `PLANT_BIT`, `ALL_COLORS` | 128, 1023 | 1023 is assumed when `restrictToColors` is absent |
| `BIN, BINS` | 10, 26 | histogram: 0-10, 10-20, ..., 240-250, 250+ |
| starving / well fed | cell energy < 50 / > 150 | |
| grid | 100-unit squares, radius `50 * 1.415`; split in four while `found > 500 and r > 6` | |
| families returned | top 25 by energy | |
| history cap | 3,000 scans | |

### pressure.py

| Constant | Value | Meaning |
|---|---|---|
| `WEEK_S` | 7 x 86400 | timeline window |
| `MATCH_S` | 600 | max time gap between a bite scan and the diet reading used for it |
| `RECENT_S` | 3600 | bites window for the region map |
| `CACHE_S` | 30 | result cache |
| `MIN_BITES` | 5 | caught bites before a family's bite diet is judged |
| `RECENT_DIET_S` | 6 x 3600 | "now" window; "before" is 48 h ago to 6 h ago |
| `MAX_POINTS` | 400 | thinning of the carnivore series |
| diet-of-bites cuts | < 0.2 grazer, < 0.5 mixed, < 0.8 mostly meat, else carnivore | |
| emerging | share >= 0.5 and (no before/now share, or now - before >= 0.15) | |
| lists | 12 prey families, 3 attackers each, 15 bite-diet families | |

### events.py

| Constant | Value | Meaning |
|---|---|---|
| `WATCH_MIN` | 200 | family size at which it is followed and can collapse or go extinct |
| `BOOM_MIN, BOOM_X, BOOM_WINDOW_S` | 200, 3.0, 3600 | family boom |
| `YOUNG_X` | 5 | "new family": `created_creatures < 5 * creatures` |
| `COLLAPSE_LEFT, COLLAPSE_WINDOW_S` | 0.2, 7200 | family collapse |
| `RECOVER` | 0.5 | collapse episode ends at this share of the peak |
| `FAMILY_COOLDOWN_S` | 10800 | no new boom/collapse this soon after the last ended |
| `SMALL, SMALL_S` | 50, 7200 | stop following |
| `GROUP_MIN, GROUP_WINDOW_S` | 100, 3600 | group crash/boom |
| `GROUP_SMOOTH` | 10 | running median length |
| `GROUP_COOLDOWN_S` | 7200 | |
| `GROUPS` | the 10 `DIET` keys with display names (note `yellow_omnivores -> "Colour-5 omnivores"`, `blind -> "Eyeless biters"`) | |
| `SAMPLE_S` | 60 | at most one stored count a minute per family |
| `KEEP_S` | 48 x 3600 | count history kept per family and group |
| `EVENTS_KEEP_S` | 30 x 86400 | events kept on disk |
| `OUT_S, OUT_POINTS` | 7 x 86400, 300 | events served; points per served series |
| `MAX_WATCH, CHECK_S` | 25, 180 | followed families; recount interval |
| `SAVE_S` | 60 | save throttle |
| hard-coded inside | boom needs 600 s of history; boom closes below 0.5 x peak; crash closes at 0.8 x from or after 3 x window; group boom closes below 0.9 x peak; plant guess `average_genome_nodes <= 1.05`; status cuts 1.2 / 0.8 against 1,800 s ago | |

### index.html (JS)

| Constant | Value |
|---|---|
| `WW, WH, MINW` | 6800, 5280, 150 (also hard-coded in 3 SVG `viewBox`es, the intro text, the HUD text and a CSS `aspect-ratio`) |
| `SHOT_S` | 30 (duplicate of the server's, not read from `/api/state`) |
| `RANGES` | 300, 900, 1800, 3600, 21600, 86400, 604800, `all` |
| section defaults | world 900 s, diet 21600 s, events 86400 s, events filter `animal`, families filter `all` |
| pressure map `MIN_A` | 10 animals |
| pressure map `BINS` | bites per 100 animals: < 0.5 `#3a6fd8`, < 1 `#9b4dca`, < 2 `#e0507a`, < 5 `#f59a45`, else `#f9f3a8` |
| pressure level cuts | percentile < 0.25 Low, < 0.6 Normal, < 0.85 High, else Very high |
| smoothing | 5-scan centred moving average (pressure, meat share) |
| chart gap rule | break a line when two points are `>= gap` apart: world `max(60, 3*bucket_s)`, diet `max(240, 3*bucket_s)`, family 1200 s, pressure and carnivores 10800 s |
| lists | zones top 5, bite families top 8, victims top 8, energy families top 10, event rows top 16, bite bars last 40 scans |

---

## 3. Collector loops

Request counts are MCP `tools/call` requests. Each is one line in ALIEN's console.

| Loop | Thread | Cadence | Requests per cycle | Requests / hour (typical) | Writes |
|---|---|---|---|---|---|
| Poll | poller | every 10 s + work | 2 (`get_statistics`, `get_time_info`) | ~720 | history.csv (append), `state` |
| World picture | poller | every >= 30 s, on a poll | 1 `take_screenshot` | ~120 | memory only |
| Diet count | poller | every >= 60 s, on a poll | **9** `summarize_genomes` | ~540 | diet columns of that poll's row; `events.feed_groups` |
| Family profiles | poller | every >= 300 s, on a poll | 1 + L + V, L = lineages profiled (<= 15), V = `get_genome` calls (<= 3 per animal lineage, 1 per plant lineage): at most 1 + 15 + 45 = **61** | <= ~730 | profiles.json; `events.feed_profiles` |
| Zones | zone_worker | 300 s + work | 48 + (number of zones with animals), so **48 to 96** `summarize_genomes` | ~580-1,150 | zones.json |
| Bite scan | bite_worker | 180 s + work (work ~200 s measured) | up to 81 `find_objects` per zone with animals (max 3,888) + 4 more per dense square + `ceil(attackers / 20)` `inspect_objects` + 1 `find_objects` per landed bite + 1 `inspect_objects` per batch that has animal victims + 1 `clear_selection` | thousands to ~40,000 | bites.json |
| Energy scan | energy_worker | 600 s + work (work ~330 s measured) | 3,604 `find_objects` (68 x 53) + 4 per split + one `inspect_objects` per 20 looked-up cells per square that has animals + 1 `clear_selection` + 1 `get_statistics` | ~14,000-18,000 | energy.json |
| Events watch | events_worker | wakes every 60 s | 1 `summarize_genomes` per followed family not seen for >= 180 s, max 25 per wake | 0 to ~500 | events.json |
| Palette | on demand | at most every 60 s, only when `/api/creatures` is requested | 1 `get_parameters` | <= 60 | memory |
| Zoom view | on demand | per `/api/view.jpg` miss | 1 `take_screenshot` | by user | memory cache |
| Family snapshot | on demand | per `/api/creature.jpg` miss | 1 `summarize_genomes` + 1 `inspect_objects` + up to 8 `summarize_genomes` + 1 `take_screenshot` = **<= 11** | by user | memory cache |

Notes on the numbers:
- The docstring of server.py says the diet count is "5 more" requests and profiles "about 30". The code
  makes 9 (total, animals, 3 sensor counts, 4 seeded colours) and up to 61. [dashboard: server.py:diet, profiles.py:collect] VERIFIED
- Measured scan durations: bite scan 206.3 s for 9,134 attacker cells; energy scan 329 s for 55,608
  cells. [data: bites.json, energy.json] VERIFIED
- Measured poll spacing 10.0-10.3 s on rows without a diet count. 1,281 of 7,625 stored rows carry diet
  columns (about one in six). [data: history.csv] VERIFIED

### 3.1 Poll (poller)

```python
# every cycle [dashboard: server.py:poller, lines 371-420]
s  = get_statistics()                       # default max_lineages: top 10 [sample: get_statistics.json]
events.feed_stats(s["largest_lineages"])    # errors here are caught and only printed
ti = get_time_info()
row = {t: time.time(), time_step: s.time_step, tps: ti.tps or 0,
       cells: s.cells, lineages: s.lineages, energy_particles: s.energy_particles,
       solid_objects: s.solid_objects, total_energy: s.total_energy}
if now - last_diet >= DIET_S:  row.update(diet());  events.feed_groups(row)
append_history(row)                         # diet columns are empty on the other rows
if now - last_shot >= SHOT_S:  shot = screenshot()
state.update(connected=True, error=None, latest=row, lineages=s.largest_lineages,
             real_time=ti.real_time, running=ti.running)
if diet ran: state.diet = {...diet, t: row.t}
state.history.append(row)                   # the whole history also lives in memory
if now - last_profile >= PROFILE_S:  store.update(profiles.collect(s)); events.feed_profiles(found)
# on ANY exception: connection dropped, state.connected=False, state.error=str(e)[:200]
sleep(POLL_S)
```

Fields read from `get_statistics`: `time_step, cells, lineages, energy_particles, solid_objects,
total_energy, largest_lineages[]`. Not read: `fluid_objects`, `free_cells`. From each
`largest_lineages[]` entry the dashboard uses `lineage_id, creatures, average_generation,
created_creatures, average_cells_per_creature, average_genome_nodes`; it ignores `genomes` and
`representative_cell_id`. Fields read from `get_time_info`: `tps, real_time, running`. Not read:
`speed_limit_tps, undoable_time_steps, flashback_exists`. [sample: get_statistics.json, get_time_info.json] VERIFIED

One exception anywhere in the block (including a diet or screenshot failure) loses the whole poll: no
row is written and the page shows "Can't reach ALIEN" until the next successful poll.

### 3.2 World picture

`take_screenshot {center_x: 3400, center_y: 2640, visible_width: 6800, width: 1024, height: 795}`.
The newest JPEG is held in memory only (`state.shot`, `state.shot_at`); nothing is kept on disk.
[dashboard: server.py:screenshot] VERIFIED

### 3.3 to 3.8

The diet count, zones, profiles, bite scan, energy scan and events watch are both collectors and
derivations; they are specified once, in section 4.

---

## 4. Derived values: exact algorithms

Vocabulary used by the dashboard (its own definitions, not ALIEN's):

| Word | Definition in code |
|---|---|
| family | lineage (`lineageId`) |
| animal | *diet count, zones, profiles*: a creature whose **genome** has an `attacker` node (`has_node`). *energy scan*: a creature with a **live** cell of `cell_type == "attacker"`. *bite scan*: implied by having a live attacker cell |
| plant | any creature that is not an animal; in the bite scan, any victim **cell of colour 7** |
| hunter | a creature with >= 2 cells whose genome has a sensor node with a non-plant colour bit (so "omnivore or carnivore") |
| biter / biting cell | attacker cell |
| eyeless / blind | animal with no sensor node |

The two "animal" definitions differ for half-built creatures (genome has an attacker that is not
grown yet) and are never reconciled.

### 4.1 Diet count (`server.py:diet`, every >= 60 s, 9 requests)

`count(where)` = the leading integer of the `summarize_genomes` text (`"7,319 creatures with ..."`),
0 if the text starts with `"no "` or `"0 "`, otherwise an exception. [dashboard: server.py:count; sample: summarize_all.txt] VERIFIED

```python
total        = count()                                              # all creatures
animals      = count({has_node: {cell_types: ["attacker"]}})
with_sensor  = count({min_cells: 2, has_node: {cell_types: ["sensor"]}})
plants_seen  = count({min_cells: 2, has_node: {cell_types: ["sensor"],
                     conditions: [{path: SENSOR_COLORS, in: SEES_PLANTS}]}})
animals_seen = count({min_cells: 2, has_node: {cell_types: ["sensor"],
                     conditions: [{path: SENSOR_COLORS, in: SEES_ANIMALS}]}})

plants     = total - animals
herbivores = with_sensor - animals_seen            # no sensor looks at a non-plant colour
carnivores = with_sensor - plants_seen             # no sensor looks at the plant colour
omnivores  = plants_seen + animals_seen - with_sensor
blind      = max(0, animals - with_sensor)
for name, colour in SEEDED:  name = count({cell_colors: [colour], min_cells: 2})
```

Semantics of the filters: `has_node` tests **genome nodes**; `min_cells` and `cell_colors` test **live
cells** ("Minimum number of cells of a creature", "Creatures with at least one cell of these colors").
[schema: summarize_genomes.where] VERIFIED

Properties and flaws (all VERIFIED from the code):
- The three sensor counts do **not** require an attacker. A plant that has a sensor is counted as a
  herbivore, omnivore or carnivore. So `herbivores + omnivores + carnivores + blind` is not `animals`,
  and `blind` is clamped at 0 to hide the case where it goes negative.
- `min_cells: 2` is applied to the sensor counts but not to `animals`, so the populations differ again.
- The 9 counts are taken one after another while the simulation runs (hundreds of time steps per
  second), so the subtractions mix different moments. Negative `herbivores`/`carnivores`/`omnivores`
  are possible; only the page's carnivore chart clamps (`Math.max(0, ...)`).
- The inclusion-exclusion for `omnivores` assumes every counted sensor matches at least one of the two
  lists. A sensor whose mask is 0, or whose mode has no `restrictToColors`, breaks it.
- The path `cellType.sensor.mode.*.restrictToColors` matches **any** sensor mode that has that field.
  The object format lists `detectEnergy`, `detectSolid`, `detectFreeCell` (has `restrictToColors`) and
  `detectCreature` (has `restrictToColors`). A free-cell sensor is therefore read as a creature
  sensor. [sample: get_json_format_object.json] VERIFIED
- "Sees animals" means "mask has any bit other than bit 7". It includes the creature's own colour. In
  the captured world the dominant mask is 991 (all colours except 5, on colour-5 creatures), which
  classifies as omnivore. [sample: summarize_fields.txt] VERIFIED
- The seeded-colour counts match any creature with >= 2 cells and one cell of that colour, plants
  included. The names ("red hunters", "pink herbivores", "yellow omnivores", "blue omnivores") describe
  what was seeded, not what is measured.

### 4.2 Hunting zones (`server.py:zones`, 48-96 requests)

```python
cw, ch = 6800 / 8, 5280 / 6                       # 850 x 880
for row in 0..5, col in 0..7:
    area    = {x1: col*cw, y1: row*ch, x2: (col+1)*cw, y2: (row+1)*ch}
    animals = count({area, has_node: {cell_types: ["attacker"]}})
    hunters = 0
    if animals:
        hunters = count({area, min_cells: 2, has_node: {cell_types: ["sensor"],
                         conditions: [{path: SENSOR_COLORS, in: SEES_ANIMALS}]}})
    cell = {col, row, x: area.x1, y: area.y1, w: cw, h: ch, animals, hunters: min(hunters, animals)}
```

- `hunters` does not require an attacker; it is clamped to `animals` to hide that. VERIFIED
- How `area` assigns a creature that straddles a border (any cell inside, or centre inside) is
  UNKNOWN here; see `06-genome-queries.md`. Zone sums can differ from the world totals.
- The count of the whole grid takes long enough that zones are not simultaneous. INFERRED
- Zone names on the page are derived from `col,row` (4.9).

### 4.3 Family profiles (`profiles.py`, every >= 300 s)

**Which lineages** (`pick_lineages`): the `largest_lineages` of the poll's `get_statistics` (10 by
default) plus the lineage ids parsed from the `"Largest lineages: ..."` line of one
`summarize_genomes {where: {has_node: {cell_types: ["attacker"]}}}` (5 ids in the sample). Up to 15
lineages. The extra animal lineages have no statistics entry, so their `generation`, `ever_born` and
`cells_per_creature` are `null`. [dashboard: profiles.py:pick_lineages; sample: summarize_fields.txt] VERIFIED

**One summary per lineage** (`profile`):
`summarize_genomes {restrict_to_selection: false, count_per_creature: true, where: {lineage_ids: [id]}, fields: FIELDS}`
with 27 fields: the 3 `FIXED_FIELDS` (node level) and one `{level: "genome", path: "mutationRates.<name>.*"}`
per mutation name.

**Text parsing** (`parse_summary`), regex by regex:

| Output | Source line | Regex |
|---|---|---|
| `creatures`, `genomes` | first line | `\s*([\d,]+) creatures? with ([\d,]+) genomes?` |
| `nodes_min/max/mean` | `Nodes per genome: 1 to 19, mean 6.796` | `Nodes per genome: (\d+) to (\d+), mean ([\d.]+)` |
| `parts{type: n}` | `Nodes per cell type: digestor 17,480, ...` | `(\w+) ([\d,]+)` repeated |
| `colors{index: n}` | `Nodes per color: color 5: 49,678, ...` | `color (\d+): ([\d,]+)` repeated |
| `fields[i] = {values, mean, top[]}` | `fields[0] (node '...'): 8,435 values, 8,435 numbers from 388 to 1023, mean 990.7. Most frequent: 991 (8,399), ...` | `fields\[(\d+)\] \([^)]*\): ([\d,]+) values(?:, [\d,]+ numbers from \S+ to \S+, mean ([\d.e-]+))?` then `Most frequent: (.*)$` split on ` \((\d+)\)(, |\.?$)` |
| `examples[]` | `... e.g. for get_genome: 18582680113, ...` | `get_genome: ([\d, ]+)` |

The whole profile pipeline depends on this English text format. Any wording change in ALIEN breaks it
silently (missing matches become 0, `{}` or `[]`). [sample: summarize_fields.txt] VERIFIED

**Classification** (`classify`), with `n = max(creatures, 1)` and `sens = fields[0].top` (the most
frequent sensor masks with their counts, which is only the head of the distribution):

```python
if no attacker nodes:                      return ("Plant", "plant")
plants_only = sum(count for mask where mask == 128)
animals     = sum(count for mask where mask has other bits and not bit 128)
both        = sum(count for mask where mask has bit 128 and mask != 128)
sees_plants, sees_animals = (plants_only + both) / n, (animals + both) / n
if no sensor nodes:                        return ("Eyeless biter", "blind")
if sees_plants > 0.5 and sees_animals > 0.5: return ("Omnivore", "omnivore")
if sees_animals > 0.5:                     return ("Carnivore", "carnivore")
return ("Herbivore", "herbivore")
# afterwards: if not a plant and the first variant's genome name contains "plant": kind = "Plant turned biter"
```

The counts are sensor **nodes**, divided by **creatures**, so a family with two sensors per creature
can pass 0.5 with a quarter of its members. Families that fail both tests fall through to "Herbivore".
A family with a single attacker node among thousands of plants becomes an animal family. VERIFIED

**Other derived fields**:

```python
parts_per_creature[type] = round(parts[type] / n, 2)          # genome nodes per creature, sorted desc
rare_parts = [{type, creatures_est: parts[type], share: round(parts[type]/n, 3)}
              for type where parts[type]/n < 0.5]             # sorted by creatures_est desc
moves      = [{mode, text: MOVES.get(mode, mode), count} for each "Most frequent" value of fields[1]]
             # mode = first key of the JSON text, e.g. {"directMovement":{}} -> directMovement
offspring_every = fields[2].mean                              # mean constructor.autoTriggerInterval
rate[name] = fields[3+i].mean * fields[3+i].values / n        # sum of that mutation's sub-values per creature
mutation_groups = [{name: group, rate: round(sum(rate[k] for k in KINDS[group]), 6)}]
mutation_total  = round(sum(group rates), 6)
variants = for the first 3 example cell ids (1 for plants): get_genome(object_id) ->
           {name: genome.name, genes: [gene.name], body: body_of(genome)}
name = first variant genome name that is not empty
generation, ever_born, cells_per_creature = stat.average_generation, stat.created_creatures,
                                            stat.average_cells_per_creature
```

`creatures_est` is a node count presented as a creature count ("about N"); it assumes one such node
per creature. `parts_per_creature` is genome nodes, not live cells; the page labels it "Cells per
creature". The meaning of a mutation-rate sub-value (a probability per what?) is not established by the
dashboard; the page calls `rate * 1000` "per 1,000 copies". INFERRED at best; see `06-genome-queries.md`.

`KINDS` (display group -> `mutationRates` names):

| Group | Names |
|---|---|
| Brain wiring | `neuronMutation1`, `neuronMutation2`, `connectionMutation1`, `connectionMutation2` |
| Cell settings | `cellTypePropertiesMutation1`, `cellTypePropertiesMutation2`, `cellTypeModeMutation` |
| Cell type swap | `cellTypeMutation` |
| Body shape | `geometryMutation1`, `geometryMutation2` |
| Grow or shrink body | `addNodeMutation`, `deleteNodeMutation`, `extendGeneMutation`, `trimGeneMutation`, `voidMutation`, `copyNodeSectionMutation`, `moveNodeSectionMutation` |
| Gene shuffles | `addGeneMutation`, `duplicateGeneMutation`, `deleteGeneMutation`, `swapGeneMutation` |
| Reproduction | `constructorMutation1`, `constructorMutation2` |
| Colour | `customizationMutation` |

**Body plan** (`body_of`): every node of every gene, in order, flattened:

```python
cell = {type: first key of node.cellType (or "base")}
if type == "sensor":
    colors = node.cellType.sensor.mode.detectCreature.restrictToColors  (default 1023)
    cell.sees = "plants" if colors == 128 else "animals" if not colors & 128 else "anything"
if type == "muscle":  cell.mode = first key of node.cellType.muscle.mode (or "?")
if node.constructor:  cell.makes_offspring = True
```

It ignores gene structure (which gene, repeats, branching, angles), every non-`detectCreature` sensor
mode (those read as "anything"), node colours, neural nets, and all other cell-type settings. A body
is drawn as a straight chain whatever its real shape. VERIFIED

**History kept per lineage** (`Store.update`): on first sight `first_seen` and a `first` snapshot
(`nodes_mean, mutation_total, generation, parts_per_creature, offspring_every`); each round appends
`[t, creatures, nodes_mean, genomes]` (last 2,000). Lineages never leave `lineages{}`: the file grows
without bound (279 kB after about a day). [data: profiles.json] VERIFIED

### 4.4 Bite scan (`bites.py`, see also 10.1 for what it gets wrong)

Premise in the docstring: an attacker cell writes `stolen energy / 10` into its own signal channel 2
when it is triggered; channel 0 is read as "triggered". Engine check: the output is
`signals[Channels::AttackerSuccess] = min(1.0, max(0.0, sumEnergyToTransfer / 10))`
[src: source/Engine/Impl/Kernels/AttackerProcessor.cuh:189] VERIFIED, so the reading **saturates at 10
energy per firing**. That `AttackerSuccess` is index 2 and that channel 0 is the trigger is taken from
the dashboard's docstring; see `03-cell-behaviour-and-signals.md`. INFERRED

```python
# 1. regions: zones with animals > 0 (from zones.json in memory); whole world if no zones yet
# 2. collect_cells: for each region, centres at x1+50, x1+150, ... (< x2+50), same for y:
#       found, results = find_objects(x, y, radius 71, max_results 500)
#       if found > 500: four more searches, radius 36, at (x±25, y±25)      # no further split
#       keep results with kind == "cell": id -> (x, y, creature_id, color, cell_type)
# 3. attackers = ids with cell_type == "attacker"
# 4. for each batch of 20: inspect_objects(ids, complete: true)
#       sig = object.type.cell.neuralActivity.signals  (default [0]*8)
#       if abs(sig[0]) < 0.1: skip                    # not triggered
#       triggered += 1
#       if sig[2] > 0: landed (object, creature.lineageId, energy = sig[2] * 10)
# 5. for each landed bite, at once: victim = _victim(attacker id, attacker pos)
#       res = find_objects(x, y, radius 8, max_results 500)
#       me  = the attacker in res (None -> victim unknown)
#       victim = nearest result with kind == "cell" and a different creature_id, distance < 3.0
#       None             -> unknown += 1
#       color == 7       -> plant_bites += 1; plant_by_family[attacker lineage] += 1
#       otherwise        -> animal bite; victim lineage read with one inspect_objects per batch
# 6. clear_selection
```

Outputs of one scan:

```python
scan = {attackers, triggered, landed: plant + animal + unknown, on_plants, on_animals, unknown,
        energy_from_animals: sum of animal-bite energies, seconds}
history.append([t, on_animals, on_plants, triggered])
for each animal bite:  families[attacker].bites += 1; .energy += e; .victims[victim] += 1
                       recent.append({t, x, y, family, own: victim lineage == attacker lineage, victim})
for each family with any bite this scan:  .plant_bites += n;  .log.append([t, animal_bites, plant_bites])
```

Known properties (VERIFIED from code unless marked):
- A scan sees one firing cycle per attacker ("caught in the act"); counts are a sample, not a total.
  The docstring says a cycle is 6 time steps. The engine constant is `TIMESTEPS_PER_CELL_FUNCTION`
  [src: AttackerProcessor.cuh:86]; its value is not checked here.
- `families[].bites`, `.energy`, `.victims` count **animal bites only**; `plant_bites` is separate.
  Plant-bite energy is not recorded anywhere.
- Bite energy is the attacker's total gain in that firing. If it hit several cells, all of it is
  attributed to the single nearest victim.
- The victim is a **guess**: nearest cell of another creature within 3.0 units, looked up one request
  later, while creatures move.
- The victim's family is read a further request later; if that cell is gone, the victim is `null` and
  is filed under `"other"`.
- Where the dense fallback still returns more than 500 objects, the surplus is silently dropped.
- Attacker cells in zones that had no animals at the last zone count (up to 5+ minutes old) are not
  scanned.
- Zones are 850 x 880 but the scan grid has a 100 pitch, so the last row and column of each zone
  overlap the next zone; duplicates are removed by cell id.
- Accumulators (`families`) are never reset or pruned, except the per-family `log` (7 days). They
  survive a world reload, so totals mix worlds. `since` marks when the file was created.
- Kills are not counted, by design (docstring: turnover is too fast to attribute a disappearance).

### 4.5 Energy scan (`energy.py`)

```python
# cover the world: centres x = 50, 150, ..., 6750 (68) and y = 50, ..., 5250 (53)
def cover(x, y, r):                       # r starts at 50
    res = find_objects(x, y, radius r * 1.415, max_results 500)
    if res.found > 500 and r > 6:  recurse into 4 quarters with r/2 (50 -> 25 -> 12.5 -> 6.25 -> 3.125)
    else: for results with kind == "cell":  cells[id] = (creature_id, cell_type, energy or 0.0)
          lookup(results)

def lookup(results):                      # animals are inspected immediately
    group result cells by creature_id; for each creature not yet done:
        if any cell is a sensor:        inspect all its sensor cells (in this result)
        elif any cell is an attacker:   inspect its first cell
        else:                           skip (and not marked done)
    inspect_objects(ids, 20 at a time):
        lineage[creature.id] = creature.lineageId
        det = object.type.cell.cellType.sensor.mode.detectCreature
        if det is not None:  seen[creature.id] |= det.restrictToColors (default 1023)
# then: clear_selection; total = get_statistics(max_lineages: 0).total_energy
```

`summarize(cells)`: cells without `creature_id` are ignored. Per creature: energy sum, "has a live
attacker cell", list of cell energies. Then for `plants` (no attacker) and `animals` (attacker):

```python
ce = all cell energies of the group
{creatures, cells: len(ce), energy: round(sum(ce)),
 cell_median, cell_mean,                       # 1 decimal
 creature_median: median of per-creature energy sums,
 cells_per_creature: round(len(ce) / creatures, 2),
 starving: share of cells with e < 50,  well_fed: share with e > 150,     # 4 decimals
 hist: 26 shares, bin = min(25, int(e // 10))}
```

`families(...)`: for each inspected creature that is an animal:

```python
bits = seen.get(creature, 0)
diet = "omnivore"  if bits & 128 and bits & ~128
     else "herbivore" if bits & 128
     else "carnivore" if bits
     else "blind"
family[lineage]: creatures += 1; cells += n; energy += e; diets[diet] += 1; per-creature energies
# per family: diet = most common diet among members; creature_median; energy rounded; name from profiles
# sorted by energy desc; returned: top 25, animals_by_diet (over ALL families), number of families
```

Scan-level fields: `cells_seen`, `world_energy = round(total_energy)`, `seconds`.
History row: `[t, plants.cell_median, animals.cell_median, plants.energy, animals.energy,
plants.creature_median, animals.creature_median]`.

Properties (VERIFIED from code unless marked):
- "Energy" is the `energy` field of a `find_objects` result [sample: find_objects.json]. Which of the
  cell's energy stores that is (usable, raw, total) is defined in `02-object-model.md`. The page text
  says "the cell's usable energy; a new cell starts with 100" (page claim, not checked here).
- Energy particles, free cells and solid objects are not counted, so "share of all energy in the
  world that is in living cells" = `(plants.energy + animals.energy) / total_energy` compares a
  5-minute sweep with one instant reading.
- Only objects with `kind == "cell"` and a `creature_id` count.
- The sweep takes ~5 minutes at hundreds of steps per second. Creatures move, are born and die during
  it: cells can be counted twice or missed. The result is a statistical picture, not a census.
- A creature first met in a square where its attacker but not its sensor is visible is inspected by one
  cell, marked done and never revisited, so it is filed as `blind` even if it has a sensor.
- Diet here is per **creature** from **live** sensor cells; diet in 4.1 is per creature from **genome**
  nodes; diet in 4.3 is per **family** from the most frequent masks. Three different methods, three
  different answers, all under the same four words.
- Circles of radius 70.75 around a 100 grid overlap by design; the dict keyed by cell id dedupes.
- Searches near the right and bottom edges reach outside 0..6800 / 0..5280. Whether `find_objects`
  wraps around the world edge is UNKNOWN here.

### 4.6 History buckets (`server.py:history`, `average`)

```python
rows  = readings with t >= now - range   (all if range == "all")
span  = max(rows[-1].t - rows[0].t, 1)
width = max(span / 500, 10)                               # bucket seconds, returned as bucket_s
bucket index = int((t - rows[0].t) // width)
point[f] = mean of the non-null values of f in the bucket (None if none)   for all 18 FIELDS
point.t, point.time_step = those of the LAST row in the bucket
```

Means of counts are therefore non-integers on long ranges; diet columns average only the rows that
have them. The full history is held in memory and scanned linearly per request. VERIFIED

### 4.7 Booms and die-offs (`events.py`)

State per family: `hist [[t, n]]` (48 h, at most one point a minute), `peak`, `peak_t`, `first_t`,
`seen`, `watch`, `open{boom|collapse: event key}`, `boom_end`, `collapse_end`, `small_t`, `extinct`,
`name`, `kind`, `color`.

Inputs:
- `feed_stats(largest_lineages)` every poll. A lineage is adopted when first seen with
  `creatures >= 200`. If it is "young" (`created_creatures < 5 * creatures`) and the log is older than
  1 h, a `boom` event "appeared with N creatures (a new family)" is opened with `from = None`. If the
  family has no kind yet: `"Plant" if average_genome_nodes <= 1.05 else "Animal"`.
- `feed_profiles(profiles)` every 5 min: name, kind, dominant colour (`argmax` of `colors`), count.
- `check_watched` (worker): `summarize_genomes {where: {lineage_ids: [id]}}` for followed families not
  seen for >= 180 s, oldest first, max 25; count parsed as in 4.1, plus "any text containing `match`
  means 0".
- `feed_groups(row)` every diet count: the 10 diet columns.

`_sample(n)`: store the point (replace the last one if it is < 60 s old), drop points older than 48 h,
clear `extinct` if `n > 0`, then detect:

```python
# peak
if n >= peak or now - peak_t > 48h:  peak, peak_t = n, now

# boom
if a boom is open:
    if n > ev.peak:  ev.peak = ev.to = n; ev.duration_s = now - ev.start_t; ev.last_peak_t = now
                     ev.text = "{name} grew from {from} to {n} in {dur}"
    if n < 0.5 * ev.peak or now - ev.last_peak_t > 3600:  close; boom_end = now
elif n >= 200 and now - boom_end > 3h:
    win = points of the last 3600 s;  need the oldest stored point to be >= 600 s old
    lo  = minimum of win
    if lo.t < now and n >= 3.0 * max(lo.n, 1):  open boom(from=lo.n, to=n, peak=n, start_t=lo.t)

# collapse
if a collapse is open:
    if n < ev.to:  ev.to = n; duration; text "{name} collapsed from {peak} to {n} in {dur}"
    if n >= 0.5 * ev.peak:  close; peak, peak_t = n, now; collapse_end = now
elif now - collapse_end > 3h and peak >= 200 and 0 < n <= 0.2 * peak and now - peak_t <= 2h:
    open collapse(from=peak, to=n, peak=peak, start_t=peak_t)

# extinct
if n == 0 and not extinct and max(all stored counts, peak) >= 200:
    extinct = True; watch = False
    t = last time n > 0 if that is more than 360 s ago (then approximate_time = True) else now
    event extinct(from=last non-zero n, to=0, peak=max stored n, duration = t - first_t if seen alive twice)
    close open boom/collapse

# stop following
if n < 50 for more than 2h:  watch = False
```

Groups (`_group_sample`): keep the last 10 raw values; the stored value is their **upper median**
(`sorted(raw)[len // 2]`); `hist` holds these smoothed values. With `hi`, `lo` = max and min of the
last 3600 s of `hist`:

```python
crash:      open when hi >= 100 and v <= 0.5 * hi and hi.t < t and t - crash_end > 2h
            (from=hi, to=v, peak=hi, start_t=hi.t); while open, track lower v;
            close when v >= 0.8 * from or t - start_t > 3h
group_boom: open when v >= 100 and v >= 2 * max(lo, 1) and lo.t < t and t - boom_end > 2h
            (from=lo, to=v, peak=v, start_t=lo.t); while open, track higher v;
            close when v < 0.9 * peak or t - last_peak_t > 1h
```

Other behaviour:
- Followed families are capped at 25; when exceeded, the currently smallest stop being followed.
- First start with no events.json: **backfill** by replaying `profiles.json` lineage histories and the
  diet rows of `history.csv` in time order; those events carry `backfilled: true`. `since` becomes the
  time of the oldest replayed sample.
- Saved at most once a minute; events older than 30 days are dropped; families are forgotten when not
  followed, without events, and silent for 30 days.
- Event text is built once in English with a `{name}` placeholder that is filled when served.
- "Extinct" means "one count returned 0". It is undone silently (`extinct = False`) if a later count is
  positive, but the event stays in the log.
- A family the dashboard never saw at >= 200 can boom, collapse or die out unnoticed. Top-10 only
  covers the largest lineages; `get_statistics` can return up to 100 (`max_lineages`, max 100)
  [src: source/McpTools/Impl/McpViewTools.cpp:25,105] VERIFIED, which the dashboard does not use.

### 4.8 Predator pressure and carnivore emergence (`pressure.py`, no ALIEN requests)

Inputs: bites.json (re-read from disk), zones.json, history.csv (fully re-parsed), the profile store.
Result cached 30 s.

```python
# timeline: one entry per bite scan of the last 7 days
d = nearest diet row within 600 s of the scan           # (t, animals, hunters = omnivores + carnivores)
per_1000        = round(animal_bites / animals * 1000, 2)     # None if no diet row or animals == 0
hunters_per_100 = round(hunters / animals * 100, 2)

# zones: per zone of zones.json
bites   = number of bites.recent entries of the last 3600 s with x, y inside the zone
per_100 = round(bites / zone.animals * 100, 2)                # None if zone.animals == 0

# prey families: invert families[attacker].victims
prey[victim] = {bites: total, own: bites where attacker == victim, by: {attacker: n}}
victims = top 12 by bites: {id, name, members: profile.creatures or None, bites,
                            per_1000: round(bites / members * 1000, 2), own,
                            by: top 3 attackers [{id, name, bites}]}
# names: profile name, else best name seen in bites.json (a real name beats "Family #id"), else "Family #id"

# now
now = {animals, hunters: latest diet row,
       bites_last_scan, per_1000_last_scan: last timeline entry,
       per_1000_avg_6h: mean per_1000 over scans of the last 6 h, scans_6h}

# carnivores
series = history.csv rows of the last 7 days that have a carnivores value:
         {t, carnivores, omnivores, herbivores, animals}, thinned to <= ~400 evenly, newest kept
meat   = per scan with any bite: {t, meat_share: round(animal / (animal + plant), 3)}
per family with a bite log (not "other"), at least 5 logged bites in total:
    window(lo, hi) -> animal bites a, plant bites p, share = a / (a + p) if a + p >= 5 else None
    all = window(0, now);  six = window(now - 6h, now);  before = window(now - 48h, now - 6h)
    share  = six.share if not None else all.share
    change = six.share - before.share                          (None if either is None)
    diet   = grazer < 0.2 <= mixed < 0.5 <= mostly meat < 0.8 <= carnivore
    emerging = share >= 0.5 and (before.share is None or six.share is None or change >= 0.15)
    {id, name, members, senses: profile.kind, animal_bites: all.a, plant_bites: all.p,
     share, share_6h, share_before, change, diet, last_bite, emerging}
families = top 15 sorted by share desc, then total bites desc
now = {carnivores, animals (latest series row), meat_share_6h (mean of scan shares of last 6 h),
       meat_families (share >= 0.5), judged_families}
```

Properties (VERIFIED from code):
- `victims[].bites` is cumulative since the bite log started (and across world reloads) but `members`
  is the current size, so `per_1000` divides an all-time total by a current population. It is not a
  rate.
- `per_100` on the map divides the bites of the last hour by a zone count that is up to 5+ minutes
  old; bites are positioned where the attacker was.
- `per_1000` (timeline) is "bites caught in one snapshot per 1,000 animals"; it depends on scan
  coverage and attacker firing phase.
- "Emerging" is true for any family with share >= 0.5 and no "before" window, i.e. every new meat-biting
  family for its first 6 hours.
- The bite-based diet inherits the bite scan's victim guess (4.4, 10.1).

### 4.9 Derivations done in the page (JS)

| Value | Formula | Function |
|---|---|---|
| Delta chip | `100 * (latest[k] - first[k]) / first[k]`, `first` = first point of the last hour with a value; class flat if `abs < 1` | `vitals` |
| "Predator pressure" (ratio strip) | `1000 * diet.animals / diet.plants` "animals / 1k plants"; meter `min(1, animals / plants * 10)` | `ratios` |
| Food per cell | `latest.energy_particles / latest.cells`; meter `min(1, that)` | `ratios` |
| Animals with sensors | `100 * (animals - blind) / animals` | `ratios` |
| Dominant family | `100 * lineages[0].creatures / (diet.plants + diet.animals)`; note "family #id, gen N" | `ratios` |
| Diet share | `100 * diet[k] / (herbivores + omnivores + carnivores + blind)` (not `/ animals`) | `dietTiles`, `chart` with `share: true` |
| Zone name | thirds of the grid: `{North,"",South}` x `{west,centre,east}` -> "North-west", "Centre", "East", ... | `zoneName` |
| Zone heat | fill opacity `0.06 + 0.42 * sqrt(hunters / max hunters)` | `drawZones` |
| Busiest-region share | `100 * top zone hunters / all hunters` | `drawZones` |
| Share of caught bites on animals | `100 * scan.on_animals / (on_animals + on_plants)` (unknown bites excluded) | `drawBites` |
| Total animal bites | sum of `families[].bites` | `drawBites` |
| Bite dot opacity | `1 - 0.75 * min(1, age / 3600)` | `drawBites` |
| Energy shares | `plants.energy / (plants.energy + animals.energy)`; living share `/ world_energy` | `drawEnergy` |
| Pressure 5-scan average | mean of `per_1000` over scans `i-2..i+2` (nulls skipped) | `drawPressure` |
| Pressure level | percentile of `now.per_1000_avg_6h` among all `per_1000` of the week (`<=` count / n) | `prLevel` |
| Quantiles | sorted `per_1000`: min, `sorted[floor(0.5 n)]`, max | `drawPressure` |
| Hunters per 100 (gauge) | `100 * now.hunters / now.animals` | `drawPressure` |
| Own-family bite share | `100 * own / bites` | `drawPressure` |
| Meat share 5-scan average | mean of `meat_share` over scans `i-2..i+2`, x 100 | `drawCarnivores` |
| Body-size change | `p.nodes_mean - p.first.nodes_mean` | `famDetail` |
| Mutation bars | width `rate / max rate over all families`, value `rate * 1000` | `famDetail` |
| Colour mix | `colors[c] / sum(colors)`, hex from `palette[c]` | `famColors` |
| Variant difference | bodies compared cell by cell on `type + sees + mode`, plus gene count | `famDetail` |
| Event kind | `scope == "group"` -> group; `kind == "Plant"` -> plant; else animal | `evKind` |
| Food web sizes | node radius `7 + 46 * sqrt(v / max)`; edge width `min(6, 1 + 12 * sqrt(min(a, b) / max))` | `foodWeb` |

The ratio strip's "Predator pressure" (animals per 1,000 plants) and the Predator pressure section
(animal bites per 1,000 animals) are two unrelated numbers with the same name.

---

## 5. Stored files

All in `tools/dashboard/`, git-ignored, rewritten by the running server. JSON files are written to
`<name>.tmp` then `os.replace`d. There is no schema version in any file, no world identifier, and no
reset when a different world is loaded.

### 5.1 history.csv

Append-only, one row per successful poll, never trimmed (724 kB for 7,625 rows, about 21 hours).
Loaded fully into memory at start; if the header differs from `FIELDS` the file is rewritten with the
current columns (unknown columns dropped, missing ones empty). [dashboard: server.py:load_history] VERIFIED

```ts
/** One CSV row. Empty string = not measured on this poll. All values parse as float. */
type HistoryRow = {
  t: number;                 // unix seconds (float), dashboard clock
  time_step: number;         // get_statistics.time_step
  tps: number;               // get_time_info.tps, 0 if missing
  cells: number;             // get_statistics.cells
  lineages: number;          // get_statistics.lineages
  energy_particles: number;  // get_statistics.energy_particles
  solid_objects: number;     // get_statistics.solid_objects
  total_energy: number;      // get_statistics.total_energy
  // the next 10 are present only on rows where the diet count ran (about 1 row in 6)
  plants?: number;
  animals?: number;
  herbivores?: number;       // can be negative (4.1)
  omnivores?: number;        // can be negative
  carnivores?: number;       // can be negative
  blind?: number;            // clamped >= 0
  red_hunters?: number;      // creatures with >= 2 cells and a cell of colour 3
  pink_herbivores?: number;  // colour 4
  yellow_omnivores?: number; // colour 5
  blue_omnivores?: number;   // colour 0
};
```

Header, exactly: `t,time_step,tps,cells,lineages,energy_particles,solid_objects,total_energy,plants,animals,herbivores,omnivores,carnivores,blind,red_hunters,pink_herbivores,yellow_omnivores,blue_omnivores` [data: history.csv] VERIFIED

`time_step` going backwards between rows means another simulation was loaded (seen in the real file:
42 million, later 667,833). Nothing marks that boundary.

### 5.2 profiles.json

```ts
type ProfilesFile = {
  updated: number | null;                    // unix seconds of the last round
  profiles: FamilyProfile[];                 // the latest round only (can be [] if nothing is alive)
  lineages: Record<string /* lineage id */, {
    first_seen: number;
    first: {                                 // snapshot at first sight
      nodes_mean: number | null;
      mutation_total: number;
      generation: number | null;
      parts_per_creature: Record<CellTypeName, number>;
      offspring_every: number | null;
    } | null;
    history: [t: number, creatures: number, nodes_mean: number | null, genomes: number][];  // last 2,000
  }>;                                        // never pruned
};

type KindKey = "plant" | "herbivore" | "omnivore" | "carnivore" | "blind";
type Kind = "Plant" | "Herbivore" | "Omnivore" | "Carnivore" | "Eyeless biter" | "Plant turned biter";
type CellTypeName = string;  // as printed by summarize_genomes: digestor, attacker, sensor, muscle, void,
                             // communicator, injector, base, reconnector, generator, defender, detonator, depot, memory

type BodyCell = {
  type: CellTypeName;
  sees?: "plants" | "animals" | "anything";  // sensors only
  mode?: string;                             // muscles only: first key of muscle.mode, "?" if none
  makes_offspring?: true;                    // node has a constructor
};

type FamilyProfile = {
  id: number;                                // lineage id
  name: string | null;                       // genome name of the first named variant
  kind: Kind;
  kind_key: KindKey;                         // "Plant turned biter" keeps the key classify() returned
  creatures: number;
  genomes: number;
  nodes_min: number | null; nodes_max: number | null; nodes_mean: number | null;
  generation: number | null;                 // average_generation; null for lineages outside the top 10
  ever_born: number | null;                  // created_creatures; null outside the top 10
  cells_per_creature: number | null;         // average_cells_per_creature; null outside the top 10
  parts_per_creature: Record<CellTypeName, number>;   // genome nodes per creature, 2 decimals, sorted desc
  rare_parts: { type: CellTypeName; creatures_est: number; share: number }[];
  moves: { mode: string; text: string; count: number }[];  // count = muscle nodes
  offspring_every: number | null;            // mean constructor.autoTriggerInterval (time steps, INFERRED unit)
  mutation_groups: { name: string; rate: number }[];        // 8 entries, order of KINDS
  mutation_total: number;
  colors: Record<string /* colour index 0-9 */, number /* nodes */>;
  variants: { name: string | null; genes: (string | null)[]; body: BodyCell[] }[];  // <= 3, plants <= 1
  examples: string[];                        // <= 20 cell ids (decimal strings)
  // added by Store.update:
  first_seen: number;
  first: ProfilesFile["lineages"][string]["first"];
  history: ProfilesFile["lineages"][string]["history"];
};
```

### 5.3 zones.json

```ts
type ZonesFile = {
  t: number;                       // unix seconds when the count FINISHED
  cols: 8; rows: 6;
  world: [6800, 5280];
  cells: {                         // 48 entries, row by row
    col: number; row: number;      // 0-based
    x: number; y: number;          // top-left corner, world units
    w: number; h: number;          // 850, 880
    animals: number;               // creatures whose genome has an attacker node, in the area
    hunters: number;               // min(hunters, animals)
  }[];
};
```

Only the latest count is kept. There is no zone history.

### 5.4 bites.json

```ts
type FamilyKey = string;           // lineage id as a string, or "other" when the lineage is unknown

type BitesFile = {
  t: number | null;                // unix seconds when the last scan finished
  since: number;                   // when this file was first created
  scan: {                          // the last scan only
    attackers: number;             // attacker cells found
    triggered: number;             // abs(signals[0]) >= 0.1
    landed: number;                // on_plants + on_animals + unknown
    on_plants: number;
    on_animals: number;
    unknown: number;               // no victim found within reach
    energy_from_animals: number;   // sum of signals[2] * 10 over animal bites, 1 decimal
    seconds: number;               // scan duration
  } | null;
  recent: {                        // animal bites of the last hour, max 3,000
    t: number;                     // scan end time (rounded), the same for all bites of a scan
    x: number; y: number;          // attacker position, rounded
    family: FamilyKey;             // attacker lineage
    own: boolean;                  // victim lineage == attacker lineage
    victim: string | null;         // victim lineage id as a string
  }[];
  families: Record<FamilyKey, {    // cumulative, never pruned
    name: string;                  // profile name, or "Family #<id>", or "Unknown"
    bites: number;                 // ANIMAL bites only
    energy: number;                // energy taken from animals, 1 decimal
    victims: Record<FamilyKey, number>;
    victim_names: Record<FamilyKey, string>;
    plant_bites?: number;          // present once the family had a bite after this feature was added
    log?: [t: number, animal_bites: number, plant_bites: number][];  // one per scan with a bite, 7 days
  }>;
  history: [t: number, animal_bites: number, plant_bites: number, triggered: number][];  // per scan, max 5,000
};
```

`/api/state` serves this without the `log` arrays (`Bites.public`). A legacy key `pending` is removed
on load. [dashboard: bites.py:Bites] VERIFIED

### 5.5 energy.json

```ts
type EnergyGroup = {
  creatures: number;
  cells: number;
  energy: number;                  // rounded sum of cell energy
  cell_median: number; cell_mean: number;
  creature_median: number;         // median of per-creature energy sums
  cells_per_creature: number;
  starving: number;                // share of cells with energy < 50, 0..1
  well_fed: number;                // share of cells with energy > 150, 0..1
  hist: number[];                  // 26 shares, bins of 10, last = 250+
};
type DietKey = "herbivore" | "omnivore" | "carnivore" | "blind";

type EnergyFile = {
  t: number | null;
  latest: {
    plants: EnergyGroup | null;    // null if no cell in the group
    animals: EnergyGroup | null;
    families: {                    // top 25 animal families by energy
      id: number;                  // lineage id; can be null if the lineage was not returned
      creatures: number; cells: number; energy: number;
      diets: Partial<Record<DietKey, number>>;   // creatures per diet
      diet: DietKey;               // the most common
      creature_median: number;
      name: string | null;         // from profiles
    }[];
    animals_by_diet?: Partial<Record<DietKey, number>>;   // over all animal families
    animal_families?: number;      // how many animal families were seen
    families_error?: string;       // only if the family step failed
    cells_seen: number;
    world_energy: number | null;   // get_statistics.total_energy, rounded
    seconds: number;
  } | null;
  history: [t: number,
            plant_cell_median: number | null, animal_cell_median: number | null,
            plant_energy: number | null, animal_energy: number | null,
            plant_creature_median: number | null, animal_creature_median: number | null][];  // max 3,000
};
```

### 5.6 events.json

```ts
type EventType = "boom" | "collapse" | "extinct" | "crash" | "group_boom";
type GroupKey = "plants" | "animals" | "herbivores" | "omnivores" | "carnivores" | "blind"
              | "red_hunters" | "pink_herbivores" | "yellow_omnivores" | "blue_omnivores";

type StoredEvent = {
  key: string;                     // `${type}:${id}:${round(t)}`
  t: number;                       // when detected (for extinct: last seen alive, if approximate_time)
  start_t: number;                 // where the episode started (the low, the peak, or t)
  type: EventType;
  scope: "family" | "group";
  id: string;                      // lineage id as a string, or GroupKey
  name: string | null;             // groups only; families are named when served
  kind: null; color: null;         // filled when served
  from: number | null;             // start value; null for "appeared as a new family"
  to: number;                      // end value so far
  peak: number;
  duration_s: number;
  text: string;                    // English sentence; families contain the placeholder "{name}"
  backfilled?: true;
  approximate_time?: true;
  last_peak_t?: number;            // booms only, internal
};

type EventsFile = {
  since: number;
  events: StoredEvent[];           // append order, kept 30 days
  families: Record<string, {
    name: string | null;
    kind: string | null;           // profile kind, or the guess "Plant" | "Animal"
    color: number | null;          // dominant colour index
    hist: [t: number, creatures: number][];   // 48 h
    peak: number; peak_t: number; first_t: number;
    seen: number;                  // last time a count arrived
    watch: boolean;
    open: Partial<Record<"boom" | "collapse", string /* event key */>>;
    boom_end?: number; collapse_end?: number; small_t?: number; extinct?: boolean;
  }>;
  groups: Partial<Record<GroupKey, {
    hist: [t: number, smoothed: number][];    // 48 h of running medians
    raw?: number[];                           // last 10 raw values
    open: Partial<Record<"crash" | "group_boom", string>>;
    crash_end?: number; boom_end?: number;
  }>>;
};
```

Size: 446 kB after about a day (280 events, 10 groups x ~1,280 points). [data: events.json] VERIFIED

### 5.7 Memory only

`state.shot` (latest world JPEG), `view_cache`, `creature_cache`, `palette`, `state.history` (a copy of
the CSV), `state.connected/error/real_time/running/lineages/latest/diet`. After a restart the page has
no picture, diet or lineage list until the first poll and diet count.

---

## 6. HTTP API (127.0.0.1:8770, GET only)

Every reply has `Cache-Control: no-store`. No CORS headers, no authentication, no versioning. Unknown
path: `404 text/plain "not found"`.

| Path | Query | Success | Failure |
|---|---|---|---|
| `/` | | `text/html` index.html, read from disk on each request | |
| `/api/state` | | `StateResponse` | |
| `/api/history` | `range` = seconds or `all`; default `21600` | `HistoryResponse` | non-numeric `range` raises inside the handler (connection closed, no JSON) |
| `/api/creatures` | | `CreaturesResponse` | |
| `/api/view.jpg` | `cx`, `cy`, `w` (world units, all required) | `image/jpeg` 1024 x 795 | `502 text/plain` (error text or `no picture`) |
| `/api/creature.jpg` | `id` = lineage id; optional `fresh` (any value) drops the cache entry | `image/jpeg` 480 x 360, header `X-Members: <n>` | `404 "no living member found"`, `502` + error text |
| `/api/shot.jpg` | (the page appends `?<shot_at>` as a cache buster) | `image/jpeg` 1024 x 795 | `404 "no picture yet"` |
| `/api/events` | | `EventsResponse` | `500 text/plain` |
| `/api/pressure` | | `PressureResponse` | `500 text/plain` |

```ts
type StateResponse = {
  connected: boolean;
  error: string | null;                // last poll exception, 200 chars
  latest: HistoryRow | null;           // the newest row (diet keys only if that poll counted diets)
  diet: (Record<GroupKey, number> & { t: number }) | null;   // the newest diet count
  lineages: LargestLineage[];          // get_statistics.largest_lineages, verbatim (04-statistics-time-and-lineages.md)
  real_time: string | null;            // get_time_info.real_time, e.g. "01:00:13:16.228"
  running: boolean | null;
  shot_at: number | null;              // unix seconds of the newest world picture
  zones: ZonesFile | null;
  first_t: number | null;              // t of the oldest history row
  readings: number;                    // number of history rows
  bites: BitesFile;                    // without families[].log
  energy: EnergyFile;                  // the whole file, history included
  poll_s: 10; diet_s: 60; bite_s: 180; energy_s: 600;
};

type HistoryResponse = {
  points: HistoryRow[];                // <= ~500 bucket means; every key present, null where no value
  bucket_s: number;                    // max(span / 500, 10); 0 when there are no points
};

type CreaturesResponse = {
  updated: number | null;
  profiles: FamilyProfile[];
  every_s: 300;
  palette: string[] | null;            // 10 hex colours by colour index, from
                                       // get_parameters("Visualization") path "Visualization.Customization colors"
};

type EventsResponse = {
  t: number;
  since: number;
  events: (Omit<StoredEvent, "key" | "last_peak_t" | "name" | "kind" | "color"> & {
    name: string | null;               // family: "<genome name> #<id>" or "Family #<id>"; group: display name
    kind: string | null;               // family kind; null for groups
    color: number | null;              // colour index; null for groups
  })[];                                // last 7 days, newest first, "{name}" already substituted in text
  watched: {
    id: string; name: string; kind: string | null; color: number | null;
    creatures: number;                 // latest count
    peak: number; peak_t: number;      // over the stored 48 h
    status: "extinct" | "growing" | "shrinking" | "steady";   // vs 30 min ago: > 1.2x, < 0.8x
    following: boolean;
  }[];                                 // followed or extinct families; alive first, largest first
  families: Record<string, [t: number, creatures: number][]>;  // <= 300 points each; watched + evented families
  groups: Partial<Record<GroupKey, [t: number, smoothed: number][]>>;   // <= 300 points each
  group_names: Record<GroupKey, string>;
};

type PressureResponse = {
  t: number;
  since: number | null;                // bites.json since
  timeline: {
    t: number; animal_bites: number; plant_bites: number;
    animals: number | null; hunters: number | null;
    per_1000: number | null; hunters_per_100: number | null;
  }[];                                 // one per bite scan, last 7 days
  zones: {
    t: number | null; cols: number | null; rows: number | null; world: [number, number] | null;
    cells: { x: number; y: number; w: number; h: number; animals: number; hunters: number;
             bites: number; per_100: number | null }[];
    bites_window_s: 3600;
  };
  victims: {
    id: string; name: string; members: number | null; bites: number;
    per_1000: number | null; own: number;
    by: { id: string; name: string; bites: number }[];
  }[];                                 // <= 12
  now: {
    animals: number | null; hunters: number | null;
    bites_last_scan: number | null; per_1000_last_scan: number | null;
    per_1000_avg_6h: number | null; scans_6h: number;
  };
  carnivores: {
    series: { t: number; carnivores: number; omnivores: number; herbivores: number; animals: number }[];
    meat: { t: number; meat_share: number }[];
    families: {
      id: string; name: string; members: number | null; senses: Kind | null;
      animal_bites: number; plant_bites: number;
      share: number | null; share_6h: number | null; share_before: number | null; change: number | null;
      diet: "grazer" | "mixed" | "mostly meat" | "carnivore" | null;
      last_bite: number; emerging: boolean;
    }[];                               // <= 15
    logged_since: number | null;
    min_bites: 5;
    now: { carnivores: number | null; animals: number | null; meat_share_6h: number | null;
           meat_families: number; judged_families: number };
  };
};
```

The palette read was checked against the running ALIEN: path `Visualization.Customization colors`,
type `color`, 10 hex strings, identical to `get_simulation_info.colors_by_index`. [live] VERIFIED

`/api/view.jpg`: `w` is clamped to 150..6800; the cache key is the rounded `(cx, cy, w)`; `cx`, `cy`
are not clamped by the server (the page clamps them).

`/api/creature.jpg` algorithm (`creature_shot`): `summarize_genomes {where: {lineage_ids: [id]}}` ->
example cell ids (plus the stored profile's `examples`) -> one `inspect_objects` on the first 20 ->
positions of those whose `creature.lineageId` matches -> for the first 8 positions count the family
inside a 150 x 112.5 box (`summarize_genomes` with `area` + `lineage_ids`) -> screenshot the densest
box at 480 x 360. `X-Members` is that count (1 if none beat it).

---

## 7. The page (`index.html`)

One static page titled "Stone Pond". Fonts from Google Fonts (Geist, Geist Mono, Instrument Serif),
the only external resource. Dark only. All charts are hand-written SVG. `prefers-reduced-motion`
disables every animation and transition.

### 7.1 Polling

| What | Interval | Request |
|---|---|---|
| `tick` | 10 s | `/api/state`, then `/api/history?range=3600` |
| sections with range <= 1 h | 10 s | `/api/history?range=<r>` per section |
| sections with range > 1 h or `all` | 60 s | same |
| `refreshCreatures` | 60 s | `/api/creatures` |
| `refreshPressure` | 60 s | `/api/pressure` (also feeds the Carnivores section) |
| `refreshEvents` | 60 s | `/api/events` |
| world picture | when `state.shot_at` changes | `/api/shot.jpg?<shot_at>` |
| zoom detail | 450 ms after the view settles, then every 15 s while zoomed and the tab is visible | `/api/view.jpg?cx&cy&w&t=<now>` |
| family snapshot | on selecting a family, or "New shot" | `/api/creature.jpg?id[&fresh=1]` |
| countdown ring | 1 s | none |

Polling does not stop when the tab is hidden (except the zoom detail). Every reply is rendered in full
again; redraw guards are `t` comparisons (`zonesAt`, `bitesAt`, `energyAt`, `prAt`, `cvT`).

### 7.2 Persistent UI state (`localStorage`)

| Key | Values | Default |
|---|---|---|
| `range-world` | a `RANGES` value | `900` |
| `range-diet` | a `RANGES` value | `21600` |
| `cr-filter` | `all`, `animal`, `plant` | `all` |
| `zones` | `on`, `off` | on |
| `ev-range` | `86400`, `259200`, `604800` | `86400` |
| `ev-filter` | `animal`, `plant`, `group`, `all` | `animal` |

Not persisted: selected family, energy diet filter, map view. No URL state (nothing is linkable).

### 7.3 Formatting helpers

`fmt` (rounded, locale thousands, "–" for null), `fmt1` (1 decimal), `pct` (rounded + "%"), `clockS`
(local HH:MM:SS), `compact` (>= 1e6 -> "1.2M", >= 1e4 -> "12k"), `timeLabel` (adds seconds below 20 min
spans, adds the date above 2 days), `niceTicks` (about 3 ticks on 1/2/2.5/5/10 steps), `smoothPath`
(clamped Catmull-Rom-like curve, tension 0.16), `tween` (numbers glide to a new value over 900 ms),
`famName(name, id)` (`"<name> #<id>"`, `"Family #<id>"`, `"Unknown family"` for `other`).

### 7.4 Shared chart component (`chart`)

Used by every time-series chart. Input: points with `t` (and optional `time_step`), a list of series
`{key, name, color}`, a formatter, and a gap in seconds.

- X = time between the first and last point; two labels only (start, end).
- Y: single series -> padded min..max, never below 0; multi-series -> 0..max x 1.08; share -> 0..100.
- A line breaks where consecutive points are `>= gap` apart ("ALIEN closed"); single-series charts get
  a gradient area under each run; multi-series charts get direct labels at the line ends, pushed apart
  to 13 px.
- An end dot with a halo on the last point of each series.
- Hover: nearest point by time, vertical crosshair, a marker per series, tooltip with each value and
  `<date time> · step <time_step>`.
- Single-series charts show the latest value (and unit) at the top right.
- Empty: "collecting…", plus "(diet counts come once a minute)" for diet charts.

`spark` is the small version (line + gradient + end dot, no axes, no hover).

### 7.5 Colour and label vocabularies

Diet colours (CSS variables): herbivores `--s1 #338ced`, omnivores `--s2 #e76624`, carnivores
`--s3 #00a888`, eyeless `--s4 #d28e05`, plants `--plant #3fae6a`, bites `--bite #ff5c7a`, accent
`--glow #5ce0cf`, second accent `--glow-2 #8fb8ff`, ok `#3fd18a`, bad `#ef6b5a`.

Seeded colours: `--red #ff3b3b` (Red hunters), `--pink #ff4fb0` (Pink herbivores), `--yel #9d4edd`
(key `yellow_omnivores`, labelled "Purple omnivores"), `--blu #3d7bff` ("Blue omnivores (2 muscles)").
These are fixed CSS values, not the live palette. Live palette on 2026-12-03 [live]:
`0 #3d7bff, 1 #b520ff, 2 #ff20b5, 3 #ff2020, 4 #ff1493, 5 #7b2cbf, 6 #90ff20, 7 #20ff20, 8 #20ffb5, 9 #8f887c`.

Cell-type vocabulary `CELL` (display name, colour, description) and glyph letter `LETTER`:

| ALIEN cell type | Name | Letter | Colour | Description shown |
|---|---|---|---|---|
| digestor | digestor | D | `#3fae6a` | eats what it touches |
| attacker | biter | B | `#e0614f` | bites other creatures |
| sensor | sensor | S | `#338ced` | sees nearby creatures |
| muscle | muscle | M | `#e7a024` | moves the body |
| void | empty | E | `#6c6e73` | a gap, does nothing |
| depot | storage | St | `#9887ef` | stores energy |
| generator | pulse | P | `#c58af9` | makes rhythm signals |
| memory | memory | Me | `#9887ef` | remembers signals |
| communicator | talker | T | `#5fc3e4` | signals to others |
| defender | armour | A | `#a8b0bd` | resists bites |
| detonator | bomb | X | `#ff7a59` | explodes |
| injector | injector | I | `#e24d8b` | injects its genome into others |
| reconnector | grabber | G | `#7fb07f` | sticks to things |
| base | plain | · | `#8a8c92` | a plain cell |

These descriptions are the dashboard's paraphrases; check them against `03-cell-behaviour-and-signals.md`
before reuse. Kind badge colours: `KIND_COLOR` = plant/herbivore/omnivore/carnivore/blind as above.
`kindLabel` maps the legacy kind `"Blind animal"` to `"Eyeless biter"`.

Event marks: boom and group_boom `▲ #3fbf9f`, collapse and crash `▼ #f2b33a`, extinct `✕ #ff5c7a`.
Bite-diet badge colours: grazer `#3fae6a`, mixed `#d2a405`, mostly meat `#f59a45`, carnivore `#ff5c7a`.

### 7.6 Page inventory, top to bottom

Each entry: element, what it shows, the fields it reads.

**A. Top bar (sticky)**

| Element | Shows | Data |
|---|---|---|
| Logo + "Stone Pond" | link to `#overview` | static |
| Nav | Overview, World, Food chain, Food web, Families (anchors; no links to Predator pressure, Carnivores, Booms and die-offs; hidden under 1050 px) | static |
| Time step | tweened number | `state.latest.time_step` |
| Running for | text before the first "." | `state.real_time` |
| Status pill | "Live" (green, pulsing), "Paused" (`running === false`), "Can't reach ALIEN" (`connected` false), "Dashboard server not running" (fetch failed), "connecting…" (initial); tooltip "updates every N s" | `state.connected, running, poll_s` |

**B. Intro** (`#overview`): headline "A living pond, evolving in real time." and a paragraph that
states the world is 6,800 x 5,280 (static text).

**C. World map card** (`#map`)

| Element | Shows | Data |
|---|---|---|
| Base picture | whole world, two `<img>` cross-fading (1.4 s) | `/api/shot.jpg`, `state.shot_at` |
| Detail picture | sharp render of the zoomed area, placed over the base at its world rectangle; removed when the view is >= 95% of the world | `/api/view.jpg` |
| Zones overlay | 8 x 6 grid lines; each zone with animals: orange rounded rectangle (opacity by hunters), "N hunters", "among N animals"; text scales with zoom (`--k = max(0.25, 1/sqrt(scale))`) | `state.zones.cells[].{x,y,w,h,hunters,animals}` |
| Bite dots | pink dot per animal bite of the last hour, fading with age; ring instead of dot when a family bit itself | `state.bites.recent[].{x,y,t,own}` |
| "HUNTING ZONES" button | toggles **both** overlays (zones and bite dots) | `localStorage.zones` |
| + / − / ⤢ buttons | zoom x2, x0.5 about the centre, reset | |
| Wheel | zoom about the cursor, factor `exp(-deltaY * 0.0018)` | |
| Drag | pan (pointer capture; works with touch) | |
| Double-click | zoom x2.2 at the point | |
| Hint | "SCROLL TO ZOOM · DRAG TO MOVE · DOUBLE-CLICK TO DIVE IN", shown only at full view | |
| HUD top-left | "LIVE VIEW", then "FULL WORLD · 6800 × 5280" or "ZOOM ×s · AT x, y" | view state |
| HUD top-right | "STEP n" and "n STEPS / S" | `state.latest.time_step, tps` |
| HUD bottom-left | "FRAME hh:mm:ss" | `state.shot_at` |
| HUD bottom-right | countdown ring and "next frame N s" / "next frame due" | `shot_at`, JS `SHOT_S = 30` |
| Decoration | corner brackets, grid lines, vignette, scanlines | static |
| Empty state | "waiting for the first picture…" | |

View limits: width 150..6800 world units, centre clamped so the view stays inside the world (no
wrap-around panning).

**D. Vitals** (right of the map)

| Element | Shows | Data |
|---|---|---|
| "Living cells" lead card | number, delta chip "▲ 8.2% · 37 min", note "all cells in the world", sparkline of the last hour | `state.latest.cells`; `/api/history?range=3600` points |
| Tile "Food particles" | number, note "energy floating free", delta, sparkline | `energy_particles` |
| Tile "Lineages" | number, note "families alive", delta, sparkline | `lineages` |
| Tile "Speed" | number, note "steps per second", delta, sparkline | `tps` |

**E. Ratio strip** (`#ratios`), four cells, each: label, number, unit, caption, meter (formulas in 4.9)

| Label | Unit | Caption | Data |
|---|---|---|---|
| Predator pressure | animals / 1k plants | "N animals graze N plants" | `state.diet.animals, plants` |
| Food per cell | particles | "free food available to each living cell" | `state.latest.energy_particles, cells` |
| Animals with sensors | % | "N eyeless biters have none" | `state.diet.animals, blind` |
| Dominant family | % of creatures | "family #id · gen N" | `state.lineages[0].{creatures, lineage_id, average_generation}`, `state.diet` |

**F. "The world over time"** (`#world`): range picker (5m 15m 30m 1h | 6h 1d 1w All), a caption
"start – end · every reading" or "· points average N s/min" (`bucket_s`), and four single-series
charts: Cells (`cells`), Food particles (`energy_particles`), Lineages (`lineages`), Speed (`tps`,
unit "steps / s"). Source: `/api/history?range=`.

**G. "Who eats what"** (`#foodweb`, nav label "Food chain"), own range picker (default 6 h)

| Element | Shows | Data |
|---|---|---|
| 5 diet tiles | Plants ("single-cell creatures", "creatures"), Herbivores ("look for plants"), Omnivores ("look for plants and animals"), Carnivores ("look for animals only"), Eyeless biters ("no sensor: bite what they bump into"); each a tweened count and "N% of animals" | `state.diet` |
| Share bar | 4 segments | `state.diet` |
| Chart "Animals by diet" | 4 lines | history `herbivores, omnivores, carnivores, blind` |
| Chart "Share of animals" | the same as % of their sum | same |
| Chart "Animals by colour" | 4 lines: Red hunters, Pink herbivores, Purple omnivores, Blue omnivores (2 muscles) | history `red_hunters, pink_herbivores, yellow_omnivores, blue_omnivores` |
| Chart "Plants" | 1 line | history `plants` |
| Chart "Animals" | 1 line | history `animals` |
| Panel "Energy: plants vs animals" | table Plants vs Animals: Energy per cell (median), Energy per creature (median, with "N cells"), Creatures, Starving cells %, Well-fed cells % | `state.energy.latest.plants/animals.{cell_median, creature_median, cells_per_creature, creatures, starving, well_fed}` |
| Energy share bar + caption | "Plants hold N% of living energy (E), animals N% (E) · N% of all energy in the world is in living cells · read hh:mm:ss" | `.energy`, `latest.world_energy`, `energy.t` |
| Energy histogram | paired bars (plants, animals) per 10-energy bin, axis 0..250, per-bar tooltip | `.hist` |
| Panel "Animal families by energy" | filter buttons All / Carnivores / Omnivores / Herbivores / Eyeless biters with creature counts; up to 10 families: diet dot, name #id, "N creatures · E energy each · mix", total energy, bar | `latest.families[].{id,name,diet,diets,creatures,creature_median,energy}`, `latest.animals_by_diet` |
| Empty states | "First reading comes about 10 minutes after the dashboard starts…"; "No carnivores anywhere in the world right now."; "None of the 25 biggest families is mostly X; N are scattered across smaller ones." | |
| Disclosure "How energy is read" | explanation; states "about 45,000" cells, "a new cell starts with 100", starving < 50, well fed > 150 | static |
| Disclosure "How this is worked out" | explanation of sensor-colour diets; states "Biting cells attack whatever they touch" (wrong, see 10.1) | static |

**H. "Kinds of creatures"** (`#families`)

| Element | Shows | Data |
|---|---|---|
| Subtitle | "Updated hh:mm, every 5 min." | `creatures.updated, every_s` |
| Filter | All / Animals / Plants (`kind_key === "plant"`) | |
| Family card (grid, sorted by size) | colour swatch (dominant colour, tooltip "drawn in colour c (#hex)"), name or "Unnamed", `#id`, kind badge, body glyph of the first variant, creatures, sparkline of members, chips: "N variants", "N cells", "gen N", "N mutant part(s)"; click or Enter/Space selects; hover animates the glyph | `profiles[].{id,name,kind,kind_key,colors,variants[0].body,creatures,history,genomes,nodes_mean,generation,rare_parts}`, `palette` |
| Body glyph | cells in a chain along a sine wave; circle per cell coloured by type with its letter; sensors get a dashed ring, attackers a spike, the offspring-building cell a thicker outline; tooltip per cell | `variants[].body[].{type,sees,makes_offspring}` |
| Empty state | "The first family profiles arrive within a few minutes of the dashboard starting…" | |

Family detail panel (under the grid, for the selected family):

| Element | Shows | Data |
|---|---|---|
| Header | "Family #id", name, kind badge | `id, name, kind, kind_key` |
| Large glyph | body of the first variant | `variants[0].body` |
| Colours | one swatch per colour: "colour c · #hex · N% of cells" | `colors`, `palette` |
| Snapshot | live 4:3 picture of a group, caption "live · about N of family #id here", button "New shot"; messages "Finding a group on the map…", "No living member found right now." | `/api/creature.jpg`, `X-Members` |
| Fact "Alive now" | creatures | `creatures` |
| Fact "Variants" | different genomes | `genomes` |
| Fact "Body size" | mean cells, "all the same" or "min to max" | `nodes_mean, nodes_min, nodes_max` |
| Fact "Generation" | average generation, "N ever born" | `generation, ever_born` |
| Fact "Since <date>" | change in body size | `first_seen, first.nodes_mean, nodes_mean` |
| Body plan | chip list per distinct variant ("A typical member", "Another variant · N genes · N cells shorter"); dashed outline on cells that differ; ◆ on the offspring builder; note about variants with the same body | `variants[].{body, genes}` |
| How it lives | Moves ("swims straight at things (N muscles)", …, or "doesn't move, drifts with the water" / "no muscles, drifts"); Senses ("looks for plants and looks for animals", "has no sensor"); Reproduces ("tries every ~N steps") | `moves[].{text,count}`, `variants[0].body[].sees`, `offspring_every` |
| Members over time | chart, gap 1200 s | `history[][0..1]` |
| Cells per creature | bar per cell type with >= 0.05 per creature | `parts_per_creature` |
| Mutants | list "about N (P%)" per rare part, or a note | `rare_parts[].{type,creatures_est,share}` |
| Mutation chances · per 1,000 copies | bar per group (Colour hidden when 0), scaled to the maximum over all families; note "Total N per 1,000, up/down from N when first seen" | `mutation_groups, mutation_total, first.mutation_total` |
| Disclosure "What these words mean" | family, variants, mutants, generation, mutation chances | static |

**I. "Who could eat whom, and where"** (`#webzone`, nav label "Food web")

| Element | Shows | Data |
|---|---|---|
| Food web diagram | 5 nodes (Plants; Herbivores, Omnivores, Eyeless biters; Carnivores), area by count, count labels; 7 fixed edges with animated flow when both ends are non-zero; labels "graze", "bump into", "hunted" | `state.diet.{plants,herbivores,omnivores,blind,carnivores}` |
| Zones summary | "N hunters among N animals", "N of 48 regions have animals", "N% of hunters in the busiest region" | `state.zones.cells` |
| Zones list | top 5 by hunters: name, "region c,r", counts, two-part bar, button "Zoom map" (flies the map to the zone at 1.6 x its width and scrolls up) | same |
| Subtitle | "Zones counted hh:mm, every 5 min." | `zones.t` |
| Bites summary | "N animals biting animals in the last scan", "N% of caught bites hit an animal", "N animal bites caught in N scans" | `state.bites.scan.{on_animals,on_plants}`, `families[].bites`, `history.length` |
| Bite bars | last 40 scans, stacked animal + plant, tooltip per scan | `bites.history[][0..2]` |
| Key | "animal bitten", "plant bitten", "· N biting cells read, N biting" | `scan.attackers, scan.triggered` |
| "Who bites whom" | top 8 attacker families: name, "bit X ×n, Y ×n" (top 3 victims, "own family"), bites, "E energy stolen", bar | `bites.families{}.{name,bites,energy,victims,victim_names}` |
| Disclosures | "How bites are caught (and why kills can't be counted)", "How hunting zones are worked out" | static |

The food web's edges are a fixed drawing. They are not measured: no edge weight comes from bite data.

**J. "How hard animals are hunted"** (`#pressure`)

| Element | Shows | Data |
|---|---|---|
| Subtitle | "N scans this week; last hh:mm:ss." | `timeline` |
| Gauge | big number "bites per 1,000 animals" (6 h average); level badge "Low / Normal / High / Very high · higher than N% of scans this week"; gradient meter with a marker at the percentile and a tick at 50%; "calmest / typical / busiest" | `now.per_1000_avg_6h`, `timeline[].per_1000` |
| Fact "Last scan" | per-1,000 of the last scan, "N animal bites caught" | `now.per_1000_last_scan, bites_last_scan` |
| Fact "Hunters" | per 100 animals, "N of N" | `now.hunters, now.animals` |
| Chart "Bites per 1,000 animals" | 5-scan average, gap 3 h | `timeline[].{t, per_1000}` |
| Chart "Hunters per 100 animals" | line | `timeline[].hunters_per_100` |
| Region map "Where the pressure is · last hour" | world picture at 30% opacity; each zone: coloured by bites per 100 animals in 5 bins with the value and "bites/animals"; dashed outline when rated but no bites; faint outline when fewer than 10 animals; tooltip | `zones.cells[].{x,y,w,h,animals,hunters,bites,per_100}`, `/api/shot.jpg` |
| Map key | the 5 bins, "none caught", "N bites in the last hour" | same |
| "Most hunted families" | top 8 (living profiled families first): name, "N alive now" or "gone or small now", "bitten by X ×n, …", "N% by its own family", bites, "N per 1,000 members", two-tone bar; footer "Counted since <date>" | `victims[]`, `since` |
| Disclosure | "How predator pressure is measured" | static |

**K. "Watching for meat eaters"** (`#carnivores`)

| Element | Shows | Data |
|---|---|---|
| Stat 1 | carnivores by sensor "of N animals" | `carnivores.now.{carnivores, animals}` |
| Stat 2 | "% of caught bites hit animals over the last 6 hours" | `now.meat_share_6h` |
| Stat 3 | "N / M families eating mostly meat (of those with 5+ caught bites)" | `now.meat_families, judged_families`, `min_bites` |
| Chart "Carnivores by sensor" | line, clamped at 0 | `series[].{t, carnivores}` |
| Chart "Bites that hit animals" | 5-scan average % | `meat[].{t, meat_share}` |
| "Diet by family, from their bites" | up to 15: name, badge "turning carnivore", "N alive · senses like a herbivore · N animal, N plant bites · ▲ N pts vs before", diet badge "mixed · N% meat", split bar | `families[].{id,name,emerging,members,senses,animal_bites,plant_bites,change,diet,share}`, `logged_since` |
| Disclosure | "How carnivores are spotted" | static |

**L. "Explosions and extinctions"** (`#events`)

| Element | Shows | Data |
|---|---|---|
| Filters | Animals / Plants / Groups / All; 24 h / 3 days / Week | `localStorage` |
| Subtitle | "N events in range." | |
| Row chart | up to 16 rows (largest peak first), one per family or group: name and "#id · kind" on the left; filled population curve scaled to the row's own peak, in the family's palette colour; ▲ ▼ ✕ marks at their times with tooltips; right side "N now" / "N at hh:mm" (stale > 15 min) / "died out" and "peak N"; shared time ticks every 3 h / 12 h / 1 day | `events[]`, `watched[]`, `families{}`, `groups{}`, `group_names`, `palette` |
| Row chart hover | crosshair with the time; every row's right-hand value switches to its count at that time ("gone" after extinction, "–" outside its data) | same |
| "What happened" list | per event: icon, sentence, "Wed hh:mm · boom · omnivore · from earlier records", mini sparkline of the family | `events[].{t,type,text,kind,backfilled,scope,id}`, `families{}` |
| Empty states | "No booms or die-offs in this range.", "Nothing yet in this range. Booms and die-offs are logged as they happen." | |

**M. Footer**: "READS FROM ALIEN EVERY 10 S · HISTORY KEPT IN HISTORY.CSV".

### 7.7 Collected or served but never shown

| Data | Where it stops |
|---|---|
| `solid_objects`, `total_energy` history | stored every poll; no chart, no tile (`total_energy` only via the energy scan's `world_energy`) |
| `energy.history` (7 columns, per scan) | served in `/api/state`; never charted. There is no energy-over-time view |
| `bites.scan.landed, unknown, energy_from_animals, seconds` | served; unused |
| `bites.history[][3]` (triggered per scan) | unused |
| `bites.families[].plant_bites` | used only through `/api/pressure` |
| `state.error`, `first_t`, `readings`, `diet_s`, `bite_s`, `energy_s` | served; unused (`bite_s` is passed to `drawBites` and ignored) |
| `state.lineages[1..9]` | only the first entry is used; the top-10 list is never displayed as such |
| `zones.world`, `zones.cols/rows` beyond naming | unused |
| profile `cells_per_creature`, `examples`, `moves[].mode`, `variants[].name`, `variants[].genes` (names; only the count is used), `history[][2..3]` (nodes mean and genomes over time), `first.generation`, `first.parts_per_creature`, `first.offspring_every` | served; unused |
| pressure `timeline[].plant_bites/animals/hunters`, `zones.bites_window_s`, `carnivores.series[].omnivores/herbivores/animals`, `families[].share_6h/share_before/last_bite` | served; unused |
| events `watched[].peak_t/following/creatures/status`, event `start_t/from/duration_s/approximate_time` | served; unused (only inside the pre-built sentence) |
| `get_statistics.fluid_objects`, `free_cells`, lineage `genomes`, `representative_cell_id`; `get_time_info.speed_limit_tps`, `undoable_time_steps`, `flashback_exists` | never read |

---

## 8. Earlier versions

### 8.1 `archive/index.before-redesign.html` (676 lines)

The first page. It had only: header (title "Stone Pond", tagline "A live ALIEN world · 6,800 × 5,280",
time step, running for, status pill), a plain world picture with the caption "The whole world · new
picture every 30 s · taken hh:mm:ss", four vitals (Cells, Food particles, Lineages, Speed), "The world
over time" (the same 4 charts), "Who eats what" (diet tiles, share bar, 4 charts: Animals by diet, Share
of animals, Plants, Animals), "Kinds of creatures" with cards and the detail panel, and the footer. It
used `/api/state`, `/api/history`, `/api/creatures`, `/api/shot.jpg` only.

Things the old page had that the current one changed or dropped:

| Old | Current |
|---|---|
| Each vital's note said "… · vs 37 min ago" | only the lead card shows the time span; tiles keep it in a tooltip |
| Diet label "Blind", note "no sensor"; kind "Blind animal" | "Eyeless biters"; `kindLabel` still maps the old kind name |
| Mutation heading "per 1,000 copies of a cell or gene; bars compare all families" | "per 1,000 copies", the comparison note moved below |
| Family cards without glyph, colour swatch or snapshot | added |
| Sparkline and chart colour from one accent | per-series colours |

Nothing in the archive measures something the current page does not.

### 8.2 `docs/STITCH_PROMPT.md`

The design brief for the current look (dark "bioluminescent deep water", glass cards, serif headings
with one italic cyan word, mono labels, viewfinder-style map). It describes sections 1-9 of the page as
of that moment. Differences from what was built:

| Brief | Built |
|---|---|
| Ratio "HUNTERS THAT SEE 71%" | renamed "Animals with sensors" |
| Food web inside "Who eats what" with a "Food particles" node feeding Plants | food web is its own later section, starts at Plants, has no food-particle node |
| Nav: Overview, World, Food web, Families | plus "Food chain" |
| "Blind" | "Eyeless biters" |
| A mobile (375) variant to be requested afterwards | responsive breakpoints only |
| Not in the brief | zoomable map, zones, bite dots, bites, energy, predator pressure, carnivores, events, family snapshots, colour swatches |

---

## 9. Assumptions baked in as constants

Each of these is true for one world ("Stone Pond") and silently wrong for any other.

| Assumption | Where | Effect if wrong |
|---|---|---|
| World is 6800 x 5280 | `server.py` (`WORLD_W/H`, screenshot centre 3400/2640, width 6800, 1024 x 795), `energy.py` (own copy), `bites.py` (fallback region), `index.html` (`WW/WH`, 3 `viewBox`es, CSS `aspect-ratio: 6800 / 5280` and `1024 / 795`, intro text, HUD text, `gridl` background size) | wrong picture framing, zones and scans miss or overrun the world, overlays misaligned. The size is one free call away (`get_simulation_info.world_width/height`) [live] |
| Plants are colour 7 | `PLANT_BIT = 128` (server, profiles, energy), `PLANT_COLOR = 7` (bites), page text | every diet, every plant/animal bite split |
| A plant is "any creature without an attacker" | diet, zones, profiles, energy | a non-biting animal (e.g. one that only eats with digestors, or a scavenger design) is a plant; a plant that mutates one attacker node is an animal |
| Plants are single cells | page text "single-cell creatures"; events guess `average_genome_nodes <= 1.05 -> Plant` | wrong kind for unprofiled families |
| Four seeded kinds by colour: 3 red hunters, 4 pink herbivores, 5 "yellow" omnivores, 0 blue omnivores | `SEEDED`, history.csv column names, `GROUPS`, page `SEEDED` and CSS colours | columns and charts are meaningless in another world; the CSV header itself is world-specific. The colour-5 group is called yellow, purple and "Colour-5" in three places |
| World name "Stone Pond" | page title, headings, alt texts | |
| Zone grid 8 x 6 | `ZONE_COLS/ROWS`; page text "8 × 6", "every 5 min" | page text hard-codes it; naming assumes thirds |
| Attack radius 2 | `REACH = 3.0` | victims missed or wrong. The engine reads `attackerRadius` per colour from the parameters [src: AttackerProcessor.cuh:89]; the current value is in `get_parameters` (see `05-parameters-locations-and-world.md`) |
| A new cell starts with 100 energy; starving < 50; well fed > 150; histogram to 250 | `energy.py`, page text | thresholds are not derived from the world's parameters |
| A cell-function cycle is 6 time steps; creatures move ~60 units per real second | `bites.py` docstring | scan interpretation |
| Sensor default mask 1023 (all 10 colours) when `restrictToColors` is absent | `energy.py:ALL_COLORS`, `profiles.py:body_of` | diet of creatures with default sensors |
| 10 colours | masks 1..1023, palette indexing | |
| English `summarize_genomes` text format | every `count()` and `parse_summary` regex | silent zeros |
| Top-10 lineages are "the families" | poll uses the default `max_lineages` | everything about families, events and profiles is limited to them plus 5 animal lineages |
| ALIEN at `http://127.0.0.1:8765/mcp`; dashboard on port 8770 | `alien_mcp.py:URL`, `server.py:PORT` | |
| Intervals repeated as page text: "every 10 s", "once a minute", "every 5 min", "every 3 minutes", "Every 10 minutes", "about 45,000" cells, "takes about 4 minutes", "1–2 minutes" | index.html | text and behaviour drift apart when a constant changes; only `poll_s` and `every_s` are read from the server |

---

## 10. Wrong assumptions, checked against the engine

Compared with `docs/web-client/07-engine-source-and-forking.md` (uncommitted research in the main
checkout) and re-checked here against the source at `v5.0.0-beta.6` where a line is cited.

### 10.1 "Attackers bite whatever they touch"

Stated in `server.py` (docstring), the page ("Biting cells attack whatever they touch", "Eyeless
biters … bite whatever they bump into", food-web edge "bump into"), and `docs/web-client/04-derived-metrics.md`.

What the engine does [src: source/Engine/Impl/Kernels/AttackerProcessor.cuh] VERIFIED:

```text
line 43   runs only if the cell is manually triggered and rawEnergy is below a threshold
line 46-49 no attack if usableEnergy - attackerEnergyCost < minCellEnergy  (success signal set to 0)
line 89   looks at objects within attackerRadius[colour of the attacker]
line 62,66 skips solid, fluid and static objects, and objects hidden behind the creature's own body
line 72-73 MODE AttackerMode_FreeCell: target must be a FREE CELL; filtered by the attacker's own
           attackFreeCell.restrictToColors
line 117-119 MODE AttackerMode_Creature: target must be a creature CELL
line 122  never its own creature
line 126  never its own offspring (other.creature.ancestorId == own creature id)
line 134  only if the target creature isDetectedBy(low 16 bits of the attacker's creature id, target colour)
          i.e. a sensor of the attacker's own creature has tagged it
line 142-159 energy is divided by defender strength, multiplied by the food-chain colour matrix
           (attacker colour x target colour), reduced for the same lineage
           (attackerRelatedLineageProtection) and for larger targets (attackerSizeProtection)
line 164-166 a bitten cell gets event = Attacked, eventCounter = 10, eventPos = attacker position
line 177  the lineage's totalAttackedEnergy is increased (not returned by any MCP tool)
line 179-180 the attacker gets event = Attacking, eventCounter = 6
line 189  signals[AttackerSuccess] = clamp(sumEnergyToTransfer / 10, 0, 1)
```

Consequences for the dashboard:

| Dashboard belief | Correction |
|---|---|
| Eyeless animals "bite what they bump into" | In creature mode an attacker can only bite a creature that its own creature's sensors have tagged. A creature with no sensor cannot bite other creatures at all; it can only take energy from free cells (in free-cell mode). VERIFIED |
| "A herbivore will still bite an animal it runs into" | Only if one of its sensors tagged that animal. What the sensors look for is the menu, not a hint. (How tagging interacts with the sensor's colour mask is in `03-cell-behaviour-and-signals.md`.) |
| Victim = nearest cell of another creature within 3 units | A guess. The engine marks the real victim: the bitten cell has `event = 2` (Attacked), `eventCounter > 0`, `eventPos` = the attacker's position, visible through `inspect_objects` for about 60 time steps (per the main-checkout research; the counter decrement rate is not re-checked here). The likely victim is also named by the attacker creature's sensor `lastMatch.creatureIdPart`. The dashboard uses neither |
| A bite is a plant bite if the victim cell is colour 7 | Colour is not kind. Also, an attacker in **free-cell mode** bites free cells, which `find_objects` does not report as `kind == "cell"` with a creature; such bites end up as `unknown` or are pinned on the nearest innocent creature cell |
| Bite energy = `signals[2] * 10` | Saturates at 10 per firing (clamp to 1.0). It is the sum over all cells hit in that firing, and includes free-cell energy |
| An attacker never bites its own family unless by accident; the page counts "own family" bites | Same-lineage bites are allowed but scaled by `1 - attackerRelatedLineageProtection`; own offspring are never bitten. "Own family" bites found by the nearest-cell guess are suspect: a sibling swimming alongside is the nearest other creature by construction |
| Bites can only be sampled | The engine keeps `totalAttackedEnergy` per lineage, cumulative; `get_statistics` drops it (`McpViewTools.cpp`). No fork: not available. See `04-statistics-time-and-lineages.md` and `09-limits-and-costs.md` |
| Attack radius is 2 | It is a per-colour parameter (`attackerRadius`) |
| Any animal can be bitten equally | Defender cells, the food-chain colour matrix and size protection all scale or zero the bite. A matrix entry of 0 makes a colour pair inedible. The dashboard reads none of these parameters |

### 10.2 Diet from sensor colour masks

- The four diets describe **what sensors are set to detect**, and by 10.1 that also bounds what can be
  bitten in creature mode. But the dashboard's masks are read with a wildcard over all sensor modes
  (4.1), applied to creatures without attackers (4.1), and "sees animals" includes plants of any colour
  other than 7 and the creature's own colour.
- "Carnivore" requires only that no sensor includes colour 7. A creature hunting colour-6 plants would
  be a carnivore.
- The page's food web draws an edge from Eyeless biters to Plants ("bump into"). By 10.1 an eyeless
  attacker in creature mode cannot bite a plant creature.

### 10.3 "Kills can't be counted" and "extinct"

- Correct that ALIEN records no deaths or kills (per the main-checkout research: cells are deleted
  with no counter). The dashboard's reasoning ("creatures turn over too fast") is an observation of one
  world, not a property of ALIEN.
- A usable estimate exists and is not used: per lineage, `Δcreated_creatures − Δcreatures` between two
  readings (births minus net change = deaths, skewed by lineage switches and the top-N cap).
- "Extinct" is one zero count from `summarize_genomes`, which can also be a parse fallback (`"match"`
  in the text counts as 0).

### 10.4 "Generation: how many parents back, on average, to where the family started"

Page text. Per the main-checkout research a new lineage id overwrites the old one when a lineage
splits, and nothing records the parent lineage; whether `generation` restarts at a split is not
established here. Treat the page's sentence as INFERRED; see `04-statistics-time-and-lineages.md`.

### 10.5 "Ever born" (`created_creatures`)

Shown as "N ever born". Per the main-checkout research the engine credits the **parent's** lineage when
construction **starts**: offspring that die half-built count, creatures made by injectors do not, and
the counter restarts at 0 when a simulation is loaded. The dashboard's "young family" test
(`created_creatures < 5 * creatures`) inherits all three effects.

### 10.6 Counters across reloads

The dashboard never detects that a different simulation was loaded (time step going backwards, lineage
ids restarting). history.csv, bites.json totals, profiles.json lineage histories and events.json all run
on across the boundary; lineage ids from two worlds can collide in `profiles.json.lineages` and
`events.json.families`.

---

## 11. Known weaknesses and bugs

Severity is from the redesign's point of view.

### Bugs (VERIFIED in code)

1. **Boom update crashes on new-family booms.** `feed_stats` opens a boom with `from = None`
   (events.py:110). When that family grows, `_detect_family` formats `f"{ev['from']:,}"`
   (events.py:211) and raises `TypeError: unsupported format string passed to NoneType.__format__`.
   The exception aborts the rest of `feed_stats` for that poll (later lineages are not sampled, nothing
   is saved) and repeats on every poll while the episode is open; `feed_profiles` fails the same way.
   Seen repeating in a real `server.log` as `events (stats) failed: TypeError(...)` and
   `profiles failed: TypeError(...)`.
2. **Diet arithmetic can go negative** and mixes populations (4.1).
3. **Poll is all-or-nothing**: a failed diet count or screenshot discards the statistics already read
   and flips the page to "Can't reach ALIEN".
4. **`/api/history?range=abc`** raises in the handler (no error reply).
5. **`creature_cache.pop` / `view_cache` are touched from several HTTP threads** without a lock (only
   the ALIEN call is locked).
6. **Shared mutable state without locks**: `store.data`, `bite_log.data`, `energy_log.data` are read by
   HTTP threads while worker threads mutate them; `json.dumps` can meet a dict changing size.
7. **`profiles: []` when the world is empty** wipes names for the bite, energy and pressure views until
   the next non-empty round (names are looked up from the latest profiles only).
8. **Energy families with `id: null`** are possible (`lineageId` missing) and `famName(null, null)`
   prints "Family #null".
9. **Nav omits three sections** (Predator pressure, Carnivores, Booms and die-offs).
10. **Two different numbers are both called "Predator pressure"** (4.9).
11. **`kind_key` for "Plant turned biter"** stays whatever `classify` returned, so the badge colour and
    the Animals/Plants filter treat it as that diet.

### Measurement weaknesses

1. Three incompatible diet methods under the same words (4.1 genome nodes per creature, 4.3 top masks
   per family, 4.5 live sensors per creature).
2. Two incompatible "animal" definitions (genome has attacker vs live attacker cell).
3. Bites: victim guessed, plant/animal by colour, energy saturating, free-cell mode invisible, sampled
   one cycle per attacker every ~6 minutes, zones without animals skipped (4.4, 10.1).
4. Energy: a 5-minute sweep presented as one instant; particles and free cells excluded (4.5).
5. Zones: 48 to 96 sequential counts presented as one instant; hunters need no attacker.
6. Family coverage: top 10 by size plus 5 animal lineages. Everything else is invisible to profiles,
   and to events unless it was once >= 200 and in the top 10.
7. `rare_parts` and `parts_per_creature` are genome node counts labelled as creatures and cells.
8. "Most hunted … per 1,000 members" divides an all-time total by a current count.
9. Event thresholds are fixed numbers (200 creatures, x3, 20%), not relative to the world's scale.
10. No measurement carries its own quality: no scan duration, coverage, sample size or staleness is
    shown next to a number (some are stored: `scan.seconds`, `cells_seen`, `unknown`).
11. Nothing is tied to `time_step`. All series are on wall-clock time, so a paused or slowed
    simulation stretches every curve, and rates "per scan" are not rates per time step.

### Things the dashboard never looks at

Simulation parameters of any kind (radiation, mutation settings, attacker/defender/food-chain
matrices, costs), locations (layers, radiation sources), free cells and fluid, energy-particle
positions, cell age and state, creature-level fields from `inspect_objects` (generation, ancestor,
mutation counters), neural activity other than attacker channels 0 and 2, cell events, sensor
`lastMatch`, constructor state, genome structure beyond a flat cell list, anything per colour from
statistics, the simulation's speed limit and flashback state, and whether the world was reloaded.
The siblings `01` to `06` define all of these.

### Operational weaknesses

1. Load on ALIEN: with all workers running, on the order of 20,000-60,000 requests per hour, each a
   console line. Per the main-checkout research ALIEN's log is never trimmed, and tool calls that read
   the GPU hold the simulation between steps. See `09-limits-and-costs.md`.
2. The scans clear the user's selection in ALIEN.
3. Six concurrent MCP sessions; no backoff: a worker that fails retries on its normal schedule, the
   poller every 10 s.
4. Files grow without bound (history.csv, profiles.json `lineages`, bites.json `families`); the whole
   CSV is re-parsed by `/api/pressure` every 30 s and held in memory twice.
5. No schema version, no world id, no migration except the CSV header rewrite.
6. Polling only; every tab re-downloads `/api/state` (which embeds zones, bites and the full energy
   history) every 10 s.
7. Single HTML file of 1,694 lines with all rendering as string-built SVG; no tests anywhere.
8. Explanatory copy, interval numbers and world facts are hard-coded prose (section 9).
9. No accessibility beyond `role="img"` labels and keyboard selection of family cards; chart values
   are reachable only by mouse hover.

---

## 12. Checklist for the redesign: capabilities to keep

A flat list of everything a user can currently see or do. Each should be kept, replaced by something
better defined in `08-derived-metrics.md`, or dropped on purpose.

1. Connection state: live / paused / ALIEN unreachable / server down.
2. Time step, real running time, steps per second.
3. Whole-world picture, refreshed every 30 s with a countdown, cross-faded.
4. Zoom and pan into the world with a sharp re-render of the visible area, refreshed every 15 s.
5. Map overlays: zone grid with hunters and animals per zone; bite positions of the last hour, fading,
   own-family bites marked; one toggle.
6. "Zoom map" from a zone list to the map.
7. Headline counts with 1-hour change and sparkline: cells, energy particles, lineages, speed.
8. Ratios: animals per 1,000 plants, particles per cell, share of animals with sensors, share of the
   largest family.
9. Time series with range picker (5 min to all), bucket averaging, gap breaks, hover read-out with
   time and time step: cells, particles, lineages, speed, plants, animals, the four diets (counts and
   shares), the four seeded colours.
10. Diet tiles and share bar.
11. Energy comparison plants vs animals: per cell, per creature, creature counts, starving and well-fed
    shares, distribution histogram, share of world energy in living cells.
12. Animal families ranked by energy, filterable by diet, with per-family diet mix.
13. Family cards: name, id, colour as ALIEN draws it, kind, body drawing, size, trend, variants, body
    size, generation, mutant parts; filter animals/plants.
14. Family detail: live snapshot of a group on the map with "new shot"; facts; body plans of variants
    with differences marked; movement, senses, reproduction interval; members over time; parts per
    creature; rare parts; mutation chances by group compared across families and against first sight.
15. Food-web diagram sized by population.
16. Zone summary and top zones.
17. Bites: last scan summary, share on animals, running totals, per-scan bars, who bites whom with
    energy taken.
18. Predator pressure: gauge with weekly percentile, last scan, hunters per 100 animals, two trend
    charts, regional map with bins and a minimum-sample rule, most hunted families with attackers and
    own-family share.
19. Carnivore watch: carnivores by sensor, meat share of bites, families judged by their bites with a
    6 h vs earlier comparison and an "emerging" flag.
20. Booms and die-offs: detection of family boom, collapse, extinction and group crash, boom; one
    event per episode; backfill from stored data; per-family timeline rows with marks and a shared
    crosshair; event list with sentences; filters by kind and range; followed families with status.
21. Persistence across restarts for history, profiles, zones, bites, energy and events; UI choices in
    `localStorage`.
22. Plain-language explanations of every method next to the section that uses it.
