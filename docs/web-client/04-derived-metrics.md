# 4. Derived metrics: recipes

ALIEN gives raw counts and objects. These recipes turn them into the numbers a page actually shows.
Each says which calls it needs and what it costs. Several depend on conventions of a particular
world; those are marked **world convention**.

## Colour masks

Sensors, attackers and other cells restrict themselves to colours with a 10-bit mask:
bit *i* set = colour *i* included. `1023` = all colours.

```
991  = 0b1111011111  → every colour except 5
128  = 0b0010000000  → colour 7 only
```
`sees(mask, c) = (mask >> c) & 1`.

**World convention (Stone Pond):** plants are colour 7, so "sees plants" = bit 128 set. Seeded animal
kinds have their own colours: red hunters 3, pink herbivores 4, yellow omnivores 5, blue omnivores 0.
Make these settings in your backend, not constants in code.

## Plants vs animals

An **animal** is a creature with at least one attacker cell; everything else is a **plant** (in
Stone Pond plants are mostly single digestor cells).

```
total   = count()                                         # summarize_genomes, no filter
animals = count(where={"has_node": {"cell_types": ["attacker"]}})
plants  = total - animals
```
2 calls, ~0.7 s. `count()` = first number of the `summarize_genomes` reply.

## Diets (what animals hunt)

What an animal steers towards is what its sensors look for. Attackers bite anything they touch, so
this is "what it chases", not a strict menu.

```
SENSOR = "cellType.sensor.mode.*.restrictToColors"
SEES_PLANTS  = [m for m in 1..1023 if m & 128]       # masks including colour 7
SEES_ANIMALS = [m for m in 1..1023 if m & ~128]      # masks including any other colour

with_sensor  = count({"min_cells": 2, "has_node": {"cell_types": ["sensor"]}})
plants_seen  = count({"min_cells": 2, "has_node": {"cell_types": ["sensor"],
                      "conditions": [{"path": SENSOR, "in": SEES_PLANTS}]}})
animals_seen = count({... same with SEES_ANIMALS ...})

herbivores = with_sensor - animals_seen          # look only for plants
carnivores = with_sensor - plants_seen           # look only for non-plants
omnivores  = plants_seen + animals_seen - with_sensor   # both
eyeless    = max(0, animals - with_sensor)
```
3 more calls. Add one `count({"cell_colors": [c], "min_cells": 2})` per seeded colour. Total ~9
calls, ~3.5 s; run every 60 s.

Caveat: a creature with two sensors looking for different things counts as an omnivore. That's
usually what you want.

## Map zones

Cut the world into a grid (8 × 6 regions of 850 × 880 for a 6800 × 5280 world) and count per cell:

```
for each region:
  animals = count({"area": region, "has_node": {"cell_types": ["attacker"]}})
  hunters = animals and count({"area": region, "min_cells": 2,
              "has_node": {"cell_types": ["sensor"], "conditions": [{"path": SENSOR, "in": SEES_ANIMALS}]}})
```
Up to 96 calls (~35 s); skip the second when there are no animals. Run every 5 min. `area` matches
creatures with at least one cell inside, so a creature on a border counts in both regions.

## Births and generations per hour (per family)

Free: from two `get_statistics` readings of the same family.

```
births_per_hour = (created_creatures_now - created_creatures_then) / hours_between
generations_per_hour = (average_generation_now - average_generation_then) / hours_between
```
Only the top N families (≤100) appear, so keep the last value per `lineage_id` and compute when a
family shows up twice. Use readings at least 10 minutes apart for stable numbers.

## Family profiles

For each of the top families (from `get_statistics`):

1. `summarize_genomes({where: {lineage_ids: [id]}, count_per_creature: true, fields: [...]})` with fields:
   - `node cellType.sensor.mode.*.restrictToColors` → what it looks for → diet label
   - `node cellType.muscle.mode` → how it moves: `directMovement` = swims straight at things,
     `autoCrawling`/`manualCrawling` = crawls, `autoBending`/`manualBending` = wriggles
   - `node constructor.autoTriggerInterval` → how often it tries to reproduce (time steps)
   - `genome mutationRates.<kind>.*` for each mutation kind (below)
2. From the reply: creatures, genomes (variants), nodes min/mean/max (body size), cell-type counts
   (body plan), colours, example cell ids.
3. `get_genome(example_id)` for 1–3 examples → the body to draw.

About 30 calls for 10 families. Every 5 min.

Mutation kinds, grouped for display:

| Group | `mutationRates` keys |
|---|---|
| Brain wiring | neuronMutation1, neuronMutation2, connectionMutation1, connectionMutation2 |
| Cell settings | cellTypePropertiesMutation1, cellTypePropertiesMutation2, cellTypeModeMutation |
| Cell type swap | cellTypeMutation |
| Body shape | geometryMutation1, geometryMutation2 |
| Grow or shrink | addNodeMutation, deleteNodeMutation, extendGeneMutation, trimGeneMutation, voidMutation, copyNodeSectionMutation, moveNodeSectionMutation |
| Gene shuffles | addGeneMutation, duplicateGeneMutation, deleteGeneMutation, swapGeneMutation |
| Reproduction | constructorMutation1, constructorMutation2 |
| Colour | customizationMutation |

"Rare parts": cell types that appear in a family's genomes at under ~5% of nodes (e.g. a few
`injector` or `memory` nodes) are mutants trying something new.

## Where a family is (snapshot picture)

1. `summarize_genomes({where: {lineage_ids: [id]}})` → example cell ids.
2. `inspect_objects(ids)` → positions of the living ones (check `creature.lineageId`).
3. For up to 8 positions, count relatives in a 150 × 112 box around each
   (`summarize_genomes` with `area` + `lineage_ids`); take the busiest.
4. `take_screenshot({center_x, center_y, visible_width: 150, width: 480, height: 360})`.

~10 calls; cache 60 s per family.

## Bites caught in the act (method from this repo's `bites.py`)

ALIEN has no attack log, but **an attacker cell writes what its last bite stole into its own signal
channel 2** (`stolen energy / 10`) when it fires. So:

1. Pick regions with animals (from the zone grid).
2. Cover them with `find_objects` squares of radius ≤ 50 so no search hits the 500 cap; collect
   every cell with `cell_type == "attacker"`.
3. `inspect_objects` them 20 at a time. `signals[2] > 0` → it landed a bite; stolen energy =
   `signals[2] * 10`. The `creature.lineageId` is the biter's family.
4. Immediately `find_objects(radius ≈ 3)` around the biter: the nearest cell of a *different*
   creature is the victim. Colour 7 → plant bite, otherwise animal bite; inspect it for its family.
   Do this right away: at ~600 TPS creatures move ~60 world units per real second.
5. `clear_selection` when done.

A scan is a snapshot of one firing cycle per attacker, so report "bites caught in the act" per scan,
not totals. Thousands of calls; a scan of 10,590 attackers took 285 s. Every 3+ min at most.

## Energy split (method from `energy.py`)

Tile the whole world with `find_objects` squares (search radius = half-diagonal so circles cover
the corners). Any square returning `found > 500` is split into four, down to radius 6. Sum
`energy` by creature: creatures with an attacker cell are animals, the rest plants; particles are
food. 3,000–4,000 calls; every 10 min. Gives energy per cell / per creature / total for plants vs
animals, and a histogram.

## Predator pressure (no ALIEN calls)

From the stored diet counts, zones and bite scans:
- hunters per 100 animals = (omnivores + carnivores) / animals × 100
- animal bites per 1,000 animals per scan
- per region: hunters per 100 animals, bites per 100 animals
- per family diet from its own bites: share of bites on animals; `<0.2` grazer, `<0.5` mixed,
  `<0.8` mostly meat, else carnivore (judge only after ≥5 bites)

## Booms and die-offs (no extra calls, except following dropped families)

Keep a per-family series (top N every 10 s) and a per-group series (plants, animals, each diet,
every 60 s).

| Event | Rule (Stone Pond defaults) |
|---|---|
| family boom | ≥200 creatures and ≥3× its count within the last hour |
| family collapse | had ≥200, falls to ≤20% of its peak within 2 h of the peak; ends when back at 50% |
| extinction | had ≥200, counted at 0 (follow it with `summarize_genomes({lineage_ids})` once it leaves the top N) |
| group crash | falls to ≤50% of its highest value in the last hour, from ≥100 |
| group boom | doubles within an hour to ≥100 |

Judge groups on a running median of the last 10 readings: plant counts swing a lot minute to
minute. One event per episode; update it (peak, end value, duration) while it lasts, then a 3 h
cooldown before the same family can trigger again.

## Colours on the page

Draw each family and cell in the colour ALIEN uses: `colors_by_index[color]` from
`get_simulation_info` (or `Visualization.Customization colors`). A family's colour = its most common
node colour from `summarize_genomes`.
