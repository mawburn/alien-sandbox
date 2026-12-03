# 6. Web page spec

A single page that watches a running ALIEN world. This doc defines the backend API the page calls
and what each section shows. Visual design is up to you.

## Backend API

All `GET`, JSON unless noted, `Cache-Control: no-store` for live data. Every JSON reply carries
`t` (unix seconds when the data was read) so the page can show its age.

### `GET /api/live`  (poll every 10 s)

```json
{
  "status": "live",                       // live | paused | alien_offline
  "t": 1796334700,
  "time_step": 42353972,
  "real_time": "01:00:09:27",
  "tps": 421.1,
  "world": {"w": 6800, "h": 5280},
  "vitals": {"cells": 58696, "creatures": 61210, "energy_particles": 87178,
             "total_energy": 14725096, "lineages": 716, "solid_objects": 101788},
  "families": [
    {"id": 463922, "creatures": 2955, "genomes": 1781, "avg_generation": 2495.3,
     "ever_born": 603990, "births_per_h": 41200, "generations_per_h": 22.5,
     "color": "#20ff20", "name": "Green drifters", "kind": "plant"}
  ],
  "sources": [
    {"name": "Drifter", "type": "radiation_source", "x": 5871.4, "y": 476.1,
     "vx": -0.0147, "vy": -0.0071, "strength": 0.1175},
    {"name": "Top stream 2", "type": "layer", "x": 1164, "y": 1106}
  ],
  "picture": {"url": "/api/world.jpg", "t": 1796334690}
}
```
`creatures` needs one extra `summarize_genomes()` per poll or reuse the 60 s value. `name`/`kind`
come from your family profiles (or are null).

### `GET /api/world.jpg`  (refresh every 30 s)
The latest whole-world screenshot. Add `?t=<picture.t>` on the `<img>` to bust caches.

### `GET /api/history?range=<seconds|all>&fields=cells,lineages,...`
Time series averaged down to ≤500 points.
```json
{"bucket_s": 43.2, "points": [{"t": 1796313100, "time_step": 41890000, "cells": 57012,
  "lineages": 731, "plants": 52110, "animals": 7400, "herbivores": 120, "omnivores": 7100,
  "carnivores": 30, "eyeless": 150, "tps": 433}]}
```
Diet fields are present only on rows where they were measured (every 60 s); average over the rows
that have them.

### `GET /api/ecology`  (poll every 60 s)
```json
{"t": 1796334680,
 "diet": {"plants": 52110, "animals": 7400, "herbivores": 120, "omnivores": 7100,
          "carnivores": 30, "eyeless": 150, "by_color": {"3": 12, "4": 0, "5": 7319, "0": 40}},
 "zones": {"t": 1796334500, "cols": 8, "rows": 6, "w": 850, "h": 880,
           "cells": [{"col": 0, "row": 0, "animals": 210, "hunters": 190}]},
 "pressure": {"hunters_per_100_animals": 96, "animal_bites_per_1000_animals": 0.9},
 "bites": {"scan_t": 1796334487, "attackers": 10590, "landed": 33, "on_plants": 20,
           "on_animals": 7, "recent": [{"t": 1796331028, "x": 836, "y": 2845, "family": 354485,
           "victim": "plant"}]},
 "energy": {"t": 1796334300, "plants": {"total": 5.1e6, "per_cell": 98}, "animals": {"total": 1.2e6, "per_cell": 160}}}
```
Omit `bites`, `energy` and `pressure` if you don't run the scans.

### `GET /api/families`  (poll every 5 min)
```json
{"t": 1796334500, "palette": ["#3d7bff", "..."],
 "profiles": [{"id": 529384, "name": "Yellow Omnivore", "kind": "omnivore", "creatures": 795,
   "variants": 412, "body": {"min": 3, "mean": 6.1, "max": 12},
   "parts": {"digestor": 2, "attacker": 2, "muscle": 1, "sensor": 1},
   "rare_parts": ["injector"], "moves": "swims straight at things", "offspring_every": 60,
   "senses": [5, 7], "generation": 1524, "ever_born": 1250000,
   "mutation_per_1000": {"Brain wiring": 17.6, "Body shape": 3.2},
   "example_body": [{"type": "digestor", "color": 5}, {"type": "attacker", "color": 5}],
   "history": [[1796330000, 640], [1796334500, 795]]}]}
```

### `GET /api/events?since=<t>`
```json
{"events": [{"t": 1796334648, "type": "collapse", "scope": "family", "id": 529384,
  "from": 706, "to": 126, "duration_s": 187, "text": "Yellow Omnivore collapsed from 706 to 126 in 3 min"}]}
```
Types: `boom`, `collapse`, `extinct` (family); `group_boom`, `crash` (group).

### `GET /api/view.jpg?cx=&cy=&w=`  (on demand, optional)
A zoomed picture. Backend clamps `w` to [150, world width], rounds the key, caches ~8 s, and
allows one ALIEN render at a time. Drop this endpoint if the page is hosted publicly without a
backend you control.

### `GET /api/family.jpg?id=`  (on demand, optional)
Snapshot of where a family is (recipe in doc 4). Cache 60 s; header `X-Members` = relatives in view.

### `GET /api/creature?id=<cell id>`  (on demand, optional)
`inspect_objects` + `get_genome` for one creature, for a detail drawer.

## Page sections

| # | Section | Shows | Data |
|---|---|---|---|
| 1 | Header | world name, time step, real time running, live/paused/offline pill, last-update age | `/api/live` |
| 2 | World view | whole-world picture with SVG overlay: radiation sources (dot sized by `strength`, arrow for velocity), layers, optional zone heatmap and recent bites; click to zoom | `/api/world.jpg`, `/api/live.sources`, `/api/ecology`, `/api/view.jpg` |
| 3 | Vitals | cells, creatures, food particles, families, TPS, each with change over the selected range and a sparkline | `/api/live`, `/api/history` |
| 4 | Over time | range picker (5m 15m 1h 6h 1d 1w all); charts of cells, food, families, TPS | `/api/history` |
| 5 | Who eats what | plants vs animals; diet split (herbivore, omnivore, carnivore, eyeless) as counts and shares; diet over time | `/api/ecology`, `/api/history` |
| 6 | Hunting map | zone grid coloured by hunters per animal; bite dots | `/api/ecology` |
| 7 | Families | cards of the top families: colour, name, kind, population + sparkline, births/h, generation; filter plants/animals | `/api/live.families`, `/api/families` |
| 8 | Family detail | body drawing from `example_body`, body size, how it moves/senses/reproduces, members over time, mutation chances, snapshot picture | `/api/families`, `/api/family.jpg` |
| 9 | Events feed | booms, collapses, extinctions, newest first | `/api/events` |

## States

- **Loading**: skeletons; never show zeros before the first reply.
- **Live**: data age < 2 × poll interval.
- **Stale**: older than that; show the age ("updated 3 min ago"), keep the data.
- **ALIEN offline**: `status: alien_offline`; banner, last good data, charts end where data ends.
- **Paused**: `status: paused`; TPS shows 0, time step frozen, counts still valid.
- **Not measured yet**: diet, zones, families arrive minutes after start; show "first reading in ~1 min".
- **Gaps**: draw gaps in charts where readings are missing, never interpolate across them.

## Refresh plan for the page

| What | Every |
|---|---|
| `/api/live` | 10 s |
| world picture | when `live.picture.t` changes (≈30 s) |
| `/api/ecology` | 60 s |
| `/api/history` | 60 s, or on range change |
| `/api/families` | 5 min |
| `/api/events?since=` | 60 s |

Pause polling when the tab is hidden (`document.visibilityState`), resume on return.

## Checklist for a first version

1. Backend: MCP client (doc 2), poller for `/api/live` data, store, `/api/live` + `/api/world.jpg` + `/api/history`.
2. Page: header, world view with source overlay, vitals, over-time charts.
3. Add diet counts (60 s) → section 5.
4. Add family profiles (5 min) → sections 7–8.
5. Add events → section 9.
6. Optional: zones, bites and energy scans → section 6; zoom and family pictures.
