# 3. Data reference: the read tools

Every tool worth calling from a web backend, with real responses from Stone Pond
(2026-12-03, ~59,000 cells, ~420 TPS). Full untrimmed replies are in [samples/](samples/); all
arguments are in [alien-mcp-tools.json](alien-mcp-tools.json).

Conventions in every reply: ids are **strings** of digits (they exceed 2^53, so never parse them as
JS numbers); positions and velocities are `[x, y]`; fields at their default value are left out unless
you pass `complete: true`; a field holding one of several alternatives is an object with exactly one
key, e.g. `"cellType": {"digestor": {}}`; enums are integers.

| Tool | Returns | Time | Use for |
|---|---|---|---|
| `get_statistics` | world totals + top families | ~5 ms | vitals every 10 s |
| `get_time_info` | TPS, elapsed time, running | ~25 ms | vitals every 10 s |
| `get_simulation_info` | world size, palette, ALIEN's camera | ~30 ms | once at start |
| `list_locations` | radiation sources + force layers, with positions | ~25 ms | map overlay every 15 s |
| `list_parameter_groups` / `get_parameters` | simulation settings | ~30 ms | settings panel, palette |
| `summarize_genomes` | counts + genetics of any filtered population (prose) | ~350–450 ms | diets, zones, families |
| `get_genome` | one creature's full genome | ~30 ms | family detail |
| `find_objects` | ≤500 objects near a point | ~35 ms | scans, "what's here" |
| `inspect_objects` | full state of ≤20 objects | ~30 ms | scans, creature detail |
| `take_screenshot` | JPEG/PNG of any area | ~240 ms | world picture, zooms |
| `read_documentation` | ALIEN's manual | ~45 ms | help text |
| `get_json_format` | schema-by-example for objects/genomes | ~35 ms | developer reference |

---

## get_statistics

Args: `max_lineages` (0–100, default 10).

```json
{"time_step": 42353972, "solid_objects": 101788, "fluid_objects": 0, "free_cells": 0,
 "cells": 58696, "energy_particles": 87178, "total_energy": 14725095.59, "lineages": 716,
 "largest_lineages": [
  {"lineage_id": 463922, "creatures": 2955, "genomes": 1781,
   "average_cells_per_creature": 1, "average_generation": 2495.33,
   "average_genome_nodes": 1, "created_creatures": 603990,
   "representative_cell_id": "18530769213"}]}
```

| Field | Meaning |
|---|---|
| `time_step` | simulation clock; monotonic while the same world runs |
| `cells` | living cells of creatures (not creatures: a 6-cell animal counts 6) |
| `solid_objects` | rocks/walls plus other solid matter (Stone Pond's rock layout is most of these) |
| `fluid_objects`, `free_cells` | 0 in this world |
| `energy_particles` | free food particles |
| `total_energy` | all energy in the world (cells + particles + objects) |
| `lineages` | number of distinct families alive |
| `largest_lineages[]` | the top N families by living creatures |
| `.lineage_id` | stable family id (integer) |
| `.creatures` / `.genomes` | living members / distinct genome variants among them |
| `.average_generation` | mean generation of members; its rise per hour is evolutionary speed |
| `.created_creatures` | **cumulative** creatures ever born in this family; its rise per hour is the birth rate |
| `.representative_cell_id` | a cell of the family's most advanced creature; pass to `inspect_objects` / `get_genome` |

## get_time_info

```json
{"time_step": 42354002, "real_time": "01:00:09:27.306", "running": true, "tps": 421.05,
 "speed_limit_tps": null, "undoable_time_steps": 0, "flashback_exists": true}
```
`real_time` is `days:hours:minutes:seconds.ms` of wall-clock time the simulation has run.
`speed_limit_tps` is `null` when unlimited.

## get_simulation_info

```json
{"world_width": 6800, "world_height": 5280, "running": true, "time_step": 42353985,
 "visible_area": {"center_x": 3495.96, "center_y": 1113.95, "width": 1194.03, "height": 945.21},
 "selection": {"objects": 38, "energy_particles": 91},
 "colors_by_index": ["#3d7bff","#b520ff","#ff20b5","#ff2020","#ff1493",
                     "#7b2cbf","#90ff20","#20ff20","#20ffb5","#8f887c"]}
```
`colors_by_index` is the palette for colour indices 0–9 used everywhere (cells, particles, genomes).
`visible_area` is what ALIEN's own window shows right now.

## list_locations

Where the "weather" is: radiation sources (where food particles appear) and layers (areas with
their own parameters, often force fields). Moving ones have a velocity.

```json
{"locations": [
  {"location": 0, "type": "base", "name": "Base", "relative_strength": 0.001, "pinned": false},
  {"location": 1, "type": "radiation_source", "name": "Feeding West",
   "position": [1294, 2675], "velocity": [0, 0], "relative_strength": 0.529, "pinned": true},
  {"location": 3, "type": "layer", "name": "Top stream 2",
   "position": [1164, 1106], "velocity": [0, 0], "opacity": 1},
  {"location": 21, "type": "radiation_source", "name": "Drifter",
   "position": [5871.4, 476.1], "velocity": [-0.01466, -0.00706], "relative_strength": 0.1175, "pinned": true}],
 "max_layers": 20, "max_radiation_sources": 40}
```
`relative_strength` of all sources plus the base sums to 1: it's each source's share of the food.
Shapes and radii aren't here; read them with `get_parameters` at that `location` if you want to draw
circles instead of dots.

## list_parameter_groups / get_parameters

`list_parameter_groups({location})` → group names and counts (22 groups at the base: Radiation,
Physics: Motion, Cell type: Attacker, Mutations, Visualization, ...).

`get_parameters({group, location, include_descriptions})`:
```json
{"group": "Radiation", "location": 0, "location_type": "base", "parameters": [
  {"path": "Radiation.Absorption factor", "type": "number",
   "value": [0.1, 1, 1, 0.1, 0.1, 0.1, 1, 1, 1, 1], "colors": "per_color", "min": 0, "max": 1,
   "description": "The fraction of energy that a cell can absorb from an incoming energy particle ..."}]}
```
`colors` is absent (one value), `per_color` (10 values) or a matrix (10×10, row = colour, column =
target colour). At a layer or source, `enabled` says whether it overrides the base.
Useful: `Visualization` → `Visualization.Customization colors` is the drawing palette.

## summarize_genomes

The workhorse for counting. Always pass `restrict_to_selection: false` or it only looks at what is
selected in ALIEN.

Args:
- `where`: filter. All criteria must hold. Keys: `area {x1,y1,x2,y2}`, `cell_colors [0-9]`,
  `node_colors`, `lineage_ids`, `creature_ids`, `genome_ids`, `genome_names`, `min_cells`, `max_cells`,
  `min_generation`, `max_generation`, `mutation_states`, `similar_to_object_id`,
  `has_node {cell_types, colors, conditions, gene, has_constructor, indices}`, `has_gene {...}`,
  `conditions [{path, eq|ne|lt|le|gt|ge|in|exists}]`.
- `fields`: genome values to summarise, e.g. `{"level": "node", "path": "cellType.sensor.mode.*.restrictToColors"}`.
- `count_per_creature`: count each creature (share of population) instead of each genome (variety).

Cell types for `has_node.cell_types`: `base depot sensor generator attacker injector muscle defender
reconnector detonator digestor memory communicator void`.

**The reply is prose**, not JSON:
```
7,319 creatures with 3,727 genomes in 258 lineages match the filter in the whole world. Each creature counts once ...
Largest lineages: 494650 (1,803 creatures), 354485 (1,695 creatures), 529384 (795 creatures), ...
Genes per genome: 1 to 2, mean 1.01
Nodes per genome: 1 to 19, mean 6.796
Nodes per cell type: digestor 17,480, attacker 15,586, sensor 8,501, muscle 7,276, void 185, ...
Nodes per color: color 5: 49,678, color 7: 61
fields[0] (node 'cellType.sensor.mode.*.restrictToColors'): 8,435 values, 8,435 numbers from 388 to 1023, mean 990.7. Most frequent: 991 (8,399), 1023 (30), 479 (4), 388 (2).
fields[1] (node 'cellType.muscle.mode'): 7,276 values. Most frequent: {"directMovement":{}} (7,208), {"autoBending":{...}} (48), ...
Cells of example creatures with different genomes, e.g. for get_genome: 18582680113, 18584466099, 18592828867, ...
```
When nothing matches, the text starts with `No ` or `0 `. Parse with regexes (numbers have commas):

| Line | Regex |
|---|---|
| totals | `^\s*([\d,]+) creatures? with ([\d,]+) genomes?(?: in ([\d,]+) lineages?)?` |
| largest | `(\d+) \(([\d,]+) creatures?\)` (repeat) |
| nodes per genome | `Nodes per genome: (\d+) to (\d+), mean ([\d.]+)` |
| per cell type | after `Nodes per cell type: `, repeat `(\w+) ([\d,]+)` |
| per colour | `color (\d+): ([\d,]+)` |
| field stats | `fields\[(\d+)\] \([^)]*\): ([\d,]+) values(?:, [\d,]+ numbers from (\S+) to (\S+), mean ([\d.e-]+))?` |
| most frequent | after `Most frequent: `, items `value (count)`; values may be JSON objects containing commas, so split on `\) ?, ` boundaries carefully |
| examples | `get_genome: ([\d, ]+)` |

## get_genome

Args: `object_id` (any cell of the creature), `complete`.

```json
{"id": "18586177024", "name": "Yellow Omnivore", "frontAngle": -180,
 "genes": [{"name": "grazer body", "nodes": [
    {"color": 5, "cellType": {"digestor": {}}, "constructor": {"autoTriggerInterval": 60, "separation": true}},
    {"color": 5, "cellType": {"attacker": {"mode": {"attackCreature": {}}}}},
    {"color": 5, "neuralNetwork": {"connectionWeights": [1, 0.1658, 0, 0, 0, 0]},
     "cellType": {"muscle": {"mode": {"directMovement": {}}}}},
    {"color": 5, "cellType": {"sensor": {"mode": {"detectCreature": {"restrictToColors": 991}}}}}]}],
 "mutationRates": {"neuronMutation1": {"nodeProbability": 0.00573}, "...": {}}}
```
Each node is one cell the creature builds, in order. The node list is the body plan; draw it as a
chain of coloured cells. `mutationRates` has one entry per mutation kind (see doc 4).

## find_objects

Args: `x`, `y`, `radius` (0.1–200, default 5), `max_results` (1–500, default 50). Nearest first.

```json
{"found": 13, "results": [
  {"id": "18583802333", "position": [3911.78, 2865.40], "distance": 0.136, "kind": "cell",
   "color": 5, "connections": 2, "energy": 63.39, "cell_type": "muscle", "creature_id": "18582071099"},
  {"id": "18542832247", "position": [1290.68, 2672.78], "distance": 3.998, "kind": "energyParticle",
   "energy": 0.0017, "color": 5}]}
```
`found` is the total in range; `results` is capped at `max_results`. **Side effect:** it replaces
ALIEN's selection with the searched square (call `clear_selection` after a scan).

## inspect_objects

Args: `ids` (≤20), `complete`, `include_genomes`.

```json
{"objects": [{
  "object": {"id": "18584968174", "pos": [3911.649, 2865.387], "vel": [-0.00462, 0.00028], "color": 5,
    "connections": [{"objectId": "18585746875", "distance": 1, "angleFromPrevious": 180}],
    "type": {"cell": {"usableEnergy": 63.68, "age": 23724, "nodeIndex": 3, "creatureId": "18582071099",
      "cellType": {"digestor": {}},
      "neuralActivity": {"signals": [1, 0.837, 0, 0.355, 0, 0, 0, 0]}, "neuralNetwork": {}}}},
  "creature": {"id": "18582071099", "ancestorId": "18558856510", "generation": 1524, "numCells": 6,
    "genomeId": "18586177024", "lineageId": 529384, "accumulatedMutations": 2.919}}],
 "energy_particles": [],
 "not_found_ids": ["..."]}
```
- `neuralActivity.signals`: 8 channels. Attackers write their last bite into channel 2 (doc 4).
- `creature` is a sibling of `object`, present for cells of creatures. It's the cheapest way to learn
  a cell's family (`lineageId`) and generation.
- Muscle cells add `lastMovementX/Y`; sensors show what they look for (`restrictToColors`).
- Ids that died since you found them come back in `not_found_ids`.
- `include_genomes: true` adds the full genome per creature.

## take_screenshot

Args: `center_x`, `center_y`, `visible_width` (world units), `width` (≤2048 px, default 1024),
`height` (≤2048), `format` (`jpeg` default, `png`). Without view args it renders ALIEN's current view.

Reply `content`: a text caption
`"Screenshot of 1024 x 795 pixels showing the world area with center (3400.0, 2640.0), width 6800.0 and height 5279.3."`
and an image item (`data` base64, `mimeType: image/jpeg`). Whole world at 1024×795 ≈ 140 KB.
Pick `height = width * world_height / world_width` to keep the aspect. ALIEN restores its view
afterwards.

## read_documentation

No args → chapter list (`getting-started.md`, `how-life-works.md`, `cell-types.md`, `genomes.md`,
`neural-networks.md`, `energy.md`, `simulation-parameters.md`, ...). With `chapter` → the
markdown text. Good source for tooltip and glossary text on the page.

## get_json_format

`{kind: "object" | "genome"}` → an example with every field and its default. Use it while
developing to learn field names; no need to call it at runtime.

## Tools you should not call from a web backend

Everything else in [alien-mcp-tools.json](alien-mcp-tools.json) changes the world: simulation
control (`run_simulation`, `pause_simulation`, `step_*`, `load_*`, `create_simulation`,
`resize_world`), editing (`create_*`, `delete_selection`, `move_selection`, `change_object`,
`apply_force`, `mass_edit_genomes`, `inject_genome`), parameters (`set_parameters`, `add_layer`,
`delete_location`, ...), and files/network (`save_*`, `upload_simulation`,
`download_network_resource`). `set_view` moves ALIEN's window. `select_area`/`select_at` change the
selection.
