# 04. World statistics, time and lineages

Scope: the three cheap, whole-world read tools of ALIEN's MCP server (`get_statistics`, `get_time_info`, `get_simulation_info`), the exact meaning of every field they return, the semantics of a lineage, the statistics the engine holds but MCP does not return, and what the save files contain.

Engine version: ALIEN `v5.0.0-beta.6`. All `[src: ...]` references are to that tag of `github.com/chrxh/alien`, paths relative to the repo root, line numbers from that tag.

Sibling documents (not repeated here): `01-read-surface.md` (transport, all tools), `02-object-model.md` (cells, creatures, genomes per object), `05-parameters-locations-and-world.md` (parameters, external energy pool, layers), `06-genome-queries.md` (`summarize_genomes`, `get_genome`), `08-derived-metrics.md` (formulas built on this data), `09-limits-and-costs.md` (call costs).

Evidence tags: `[schema]` = `docs/web-client/alien-mcp-tools.json`; `[sample: f]` = `docs/web-client/samples/f`; `[live]` = a call made against the running server while writing this; `[src: path:line]`; `[doc: chapter.md]` = ALIEN's built-in documentation read with `read_documentation`; `[dashboard: file:function]`; `[engine-doc 02]` = `docs/alien-engine/02-statistics-and-history.md` in the main checkout (written against a later commit; a claim that carries only this tag was not re-verified at beta.6).

Confidence: **VERIFIED** (seen in a sample or in beta.6 source), **INFERRED** (follows from verified code, not observed), **UNKNOWN**.

---

## 1. Vocabulary

| Term | Exact meaning | Evidence |
|---|---|---|
| Object | Any particle of matter. Four types: solid, fluid, free cell, cell. Energy particles are **not** objects. | [doc: glossary.md] [src: source/Engine/Impl/Kernels/Entities.cuh:671-683] |
| Cell | An object of type `Cell`. Has energy, a cell type, a neural network. Normally belongs to a creature, but the creature pointer can be null. | [doc: glossary.md] [src: source/Engine/Impl/Kernels/StatisticsKernels.cu:138-144] |
| Free cell | An object of type `FreeCell`: organic matter without a genome, food. | [doc: glossary.md] |
| Solid | Connected particles forming rocks and walls. | [doc: glossary.md] |
| Fluid | Unconnected particles that flow. | [doc: glossary.md] |
| Energy particle | A separate entity that carries free energy. Counted and stored apart from objects. | [doc: glossary.md] [src: StatisticsKernels.cu:117-130] |
| Creature | A network of cells built from the same genome. A GPU struct with its own id, generation, cell counter, genome pointer and lineage id. | [doc: glossary.md] [src: Entities.cuh:442-461] |
| Genome | The blueprint of a creature. A separate GPU struct that several creatures can point to. | [doc: glossary.md] [src: source/Engine/Impl/Kernels/EntityFactory.cuh:705-718] |
| Lineage | A group of related creatures that share a lineage id. See section 6. | [doc: glossary.md] |
| Time step | The smallest unit of simulated time. Cells act every 6 time steps (one "cycle"). | [doc: glossary.md] |
| Statistics update | One run of the statistics kernels on the GPU. It produces one `StatisticsEntry`, which the engine caches. | [src: source/Engine/Impl/SimulationCudaFacade.cu:464-474] |
| Snapshot value | Recomputed from scratch at every statistics update. | |
| Cumulative value | Added to by simulation kernels during time steps and kept between updates. | [src: source/Engine/Impl/Kernels/SimulationStatistics.cuh:48-52] |

---

## 2. `get_statistics`

### 2.1 Request

```ts
interface GetStatisticsArgs {
  /** How many lineages to list in largest_lineages. Integer 0..100. Default 10. 0 returns an empty array. */
  max_lineages?: number;
}
```

[schema] [src: source/McpTools/Impl/McpViewTools.cpp:24-25,55-56,105] VERIFIED. `max_lineages: 0` is used by the current dashboard to read only the totals [dashboard: tools/dashboard/energy.py:161].

### 2.2 Response

```ts
interface Statistics {
  time_step: number;           // uint64. Time step AT THE CALL, not of the statistics (see 2.5)
  solid_objects: number;       // uint32
  fluid_objects: number;       // uint32
  free_cells: number;          // uint32
  cells: number;               // uint32
  energy_particles: number;    // uint32
  total_energy: number;        // double. Internal energy only (see 2.3)
  lineages: number;            // count of ALL living lineages, not capped by max_lineages
  largest_lineages: LineageSummary[];   // length = min(max_lineages, lineages)
}

interface LineageSummary {
  lineage_id: number;                   // uint32
  creatures: number;                    // uint32
  genomes: number;                      // uint32
  average_cells_per_creature: number;   // double, 0 when creatures == 0
  average_generation: number;           // double, 0 when creatures == 0
  average_genome_nodes: number;         // double, 0 when genomes == 0
  created_creatures: number;            // uint64, cumulative (see 2.4.3)
  representative_cell_id?: string;      // uint64 as decimal string. ABSENT when the engine value is 0
}
```

Field order and names are exactly those built in [src: McpViewTools.cpp:114-139]. Real reply: [sample: get_statistics.json]. VERIFIED.

There are no other fields. In particular the reply has no creature total, no external energy, no TPS, no world size and no version.

### 2.3 World counters, field by field

All six are snapshot values from `ObjectStatisticsEntry` [src: source/Engine/Interface/StatisticsEntry.h:6-14].

| Field | Engine field | Unit | Exact meaning | When 0 / absent | Evidence |
|---|---|---|---|---|---|
| `time_step` | `getCurrentTimestep()` | time steps | The simulation clock when the tool call was served. | Never absent | [src: McpViewTools.cpp:130] VERIFIED |
| `solid_objects` | `numSolidObjects` | objects | Number of objects with type `Solid`. Each particle of a rock or wall counts as one. | 0 if none | [src: StatisticsKernels.cu:99,106] VERIFIED |
| `fluid_objects` | `numFluidObjects` | objects | Number of objects with type `Fluid`. | 0 if none ([sample: get_statistics.json] shows 0) | [src: StatisticsKernels.cu:100,107] VERIFIED |
| `free_cells` | `numFreeCellObjects` | objects | Number of objects with type `FreeCell`. | 0 if none | [src: StatisticsKernels.cu:101,108] VERIFIED |
| `cells` | `numCellObjects` | objects | Number of objects with type `Cell`. Every cell counts: cells of creatures, cells whose creature pointer is null, seeds, cells under construction, dying cells. It is **not** a creature count. | 0 if none | [src: StatisticsKernels.cu:102,109,136] VERIFIED |
| `energy_particles` | `numEnergyParticles` | particles | Number of non-empty entries in the energy particle array. | 0 if none | [src: StatisticsKernels.cu:117-130] VERIFIED |
| `total_energy` | `totalInternalEnergy` | energy units | Sum of the energy of every object plus the energy of every energy particle. **Excludes the external energy pool.** | 0 in an empty world | [src: StatisticsEntry.h:13] [src: StatisticsKernels.cu:103,110,123,126,136] VERIFIED |

Energy of one object, as summed into `total_energy` [src: Entities.cuh:576-586,671-683] VERIFIED:

```ts
function objectEnergy(o: EngineObject): number {
  switch (o.type) {
    case "Cell":
      return o.usableEnergy + o.rawEnergy
           + (o.constructorAvailable ? o.constructor.reservedEnergy : 0)
           + (o.cellType === "Depot" ? o.depot.storedUsableEnergy : 0);
    case "FreeCell": return o.freeCell.energy;
    case "Solid":    return o.solid.energy;
    case "Fluid":    return o.fluid.energy;
  }
}
// total_energy = sum(objectEnergy(o) for all objects) + sum(p.energy for all energy particles)
```

Notes:

- Total system energy = `total_energy` + external energy pool. The pool level is the parameter `External energy amount` in group `Guided energy supply` (see `05-parameters-locations-and-world.md`). With a finite pool, internal plus external stays constant [doc: evolution.md].
- Precision: each GPU warp (up to 32 threads) sums in 32-bit float, then adds into a 64-bit total [src: StatisticsKernels.cu:103,123] [src: SimulationStatistics.cuh:158-161]. Expect the last digits of `total_energy` to jitter between updates even in a closed system. INFERRED from the float partial sums.
- Counters are `uint32`; they wrap only above 4.29 billion entities, which is not reachable.

### 2.4 `lineages` and `largest_lineages`

#### 2.4.1 What a lineage entry is

At every statistics update the engine builds one entry per lineage id that has **at least one creature with at least one cell object in the world** [src: SimulationStatistics.cuh:210-218] VERIFIED. Counting rules [src: StatisticsKernels.cu:134-194] VERIFIED:

- The kernel walks all objects. Only objects of type `Cell` with a non-null creature pointer take part. Free cells, solids, fluids, energy particles and creature-less cells never contribute to any lineage field.
- Each creature is counted once, by the first of its cells the kernel reaches (a scratch flag on the creature prevents double counting).
- Each genome struct is counted once, for the lineage of the first cell that claims it.
- A creature with zero cell objects (an offspring that was allocated but has no built cell yet) is not counted.
- Capacity: the per-update lineage table has 262,144 slots (`1 << 18`). Creatures of lineages that do not fit are silently not counted [src: source/Engine/Impl/Kernels/LineageIdMap.cuh:18-20] [src: StatisticsKernels.cu:147-151].

`lineages` = number of such entries, i.e. the number of distinct lineage ids alive at the last update. It is the full count, independent of `max_lineages` [src: McpViewTools.cpp:137] VERIFIED.

#### 2.4.2 Selection and order of `largest_lineages`

```cpp
auto lineages = statistics.lineageEntries;                       // engine order: ascending lineageId
std::ranges::sort(lineages, std::ranges::greater(), &LineageStatisticsEntry::numCreatures);
for (auto const& lineage : lineages | std::views::take(maxLineages)) { ... }
```

[src: McpViewTools.cpp:109-112] [src: source/Engine/Impl/Kernels/SimulationStatistics.cu:41] VERIFIED.

- Sorted by `creatures`, descending.
- Tie order between lineages of equal size is unspecified: `std::ranges::sort` is not a stable sort. INFERRED. A client must not rely on it; sort ties by `lineage_id` on its own side if it needs a stable order.
- Length is `min(max_lineages, lineages)`. The hard cap is 100. Lineages beyond the 100 largest cannot be read with this tool.
- The array is rebuilt on every call from the cached entry. It costs no GPU work [src: SimulationCudaFacade.cu:482-490].

#### 2.4.3 `LineageSummary` fields

| Field | Engine source | Kind | Exact meaning | Evidence |
|---|---|---|---|---|
| `lineage_id` | `lineageId` (uint32) | key | The lineage id (section 6). | [src: StatisticsEntry.h:18] VERIFIED |
| `creatures` | `numCreatures` | snapshot | Number of creature structs of this lineage that have at least one cell object. Includes offspring still attached to and being built by their parent, once their first cell exists. | [src: SimulationStatistics.cuh:179-186] VERIFIED |
| `genomes` | `numGenomes` | snapshot | Number of distinct genome structs carried by those creatures. | [src: SimulationStatistics.cuh:188-195] VERIFIED |
| `average_cells_per_creature` | `sumCreatureCells / numCreatures` | snapshot | Mean of `creature.numCells` over the counted creatures. `numCells` is the creature's own cell counter, not a recount of objects. | [src: McpViewTools.cpp:113,118] [src: StatisticsKernels.cu:149] VERIFIED |
| `average_generation` | `sumCreatureGenerations / numCreatures` | snapshot | Mean of `creature.generation` over the counted creatures. Generation is parent generation + 1, set when the offspring struct is cloned. | [src: McpViewTools.cpp:119] [src: EntityFactory.cuh:712] VERIFIED |
| `average_genome_nodes` | `sumGenomeNodes / numGenomes` | snapshot | Mean, **per distinct genome**, of the total node count over all genes of the genome. A genome shared by 50 creatures counts once. | [src: McpViewTools.cpp:120] [src: StatisticsKernels.cu:178-187] VERIFIED |
| `created_creatures` | `numCreatedCreatures` (uint64) | cumulative | Number of offspring creatures whose construction was **started** by constructors and credited to this lineage id. Details below. | [src: source/Engine/Impl/Kernels/ConstructorProcessor.cuh:306-313] VERIFIED |
| `representative_cell_id` | `representativeCellId` (uint64) | snapshot | Object id of one cell of a creature that has the highest generation in the lineage. Pass it to `inspect_objects` (see `02-object-model.md`). Sent as a decimal string; left out when the engine value is 0 ("not set"). | [src: McpViewTools.cpp:123-125] [src: StatisticsEntry.h:27] VERIFIED |

How the averages are computed [src: McpViewTools.cpp:113]:

```cpp
auto average = [](auto sum, auto count) { return count > 0 ? toDouble(sum) / count : 0.0; };
```

The sums themselves are not returned. To get them back: `sumCreatureCells = average_cells_per_creature * creatures`, `sumCreatureGenerations = average_generation * creatures`, `sumGenomeNodes = average_genome_nodes * genomes` (exact up to double rounding).

**`genomes` is usually lower than `creatures`.** Creating an offspring copies the parent's creature struct including its genome pointer [src: EntityFactory.cuh:705-718]. A creature swaps in a mutated copy of its genome once, when it starts to build its first offspring, and all its offspring inherit that copy [doc: glossary.md, "Mutation"]. So a parent and its not-yet-reproducing offspring share one genome struct. `genomes / creatures` is roughly the share of creatures that already own a genome of their own. INFERRED. [sample: get_statistics.json] shows 2009 genomes for 3385 creatures.

**`created_creatures` in detail** VERIFIED unless marked:

- It goes up by 1 in `findOrCreateNewCreature` when a constructor finds no offspring struct to continue and clones its own creature [src: ConstructorProcessor.cuh:283-314]. That is the **start** of construction, before the first cell of the offspring exists. An offspring that dies or is abandoned half-built still counts.
- It is credited to `result->lineageId`, the id the clone copied from the parent at that moment [src: ConstructorProcessor.cuh:309-311]. The parent mutates (and may switch lineage, section 6.2) when it starts its first offspring [doc: evolution.md]; if the mutation kernel runs before construction in the same step, the offspring and the count belong to the parent's **new** lineage [engine-doc 02, kernel order not re-verified at beta.6].
- The only call site of `incCreatedCreature` is the constructor. Creatures made by an **injector** cell are cloned without the call [src: source/Engine/Impl/Kernels/InjectorProcessor.cuh:73-75]. Creatures added by paste, load, `create_seed` or other tools are not counted. INFERRED from the single call site.
- It is a property of the lineage id, not of a creature. When a creature leaves a lineage by founding a new one, the old lineage keeps its count.
- It restarts at 0 on some actions (section 7).
- If the lineage has never had an increment since the last reset, the value is 0 [src: SimulationStatistics.cuh:220-228].

**`representative_cell_id` in detail** VERIFIED:

- The first kernel records the highest `generation` among the lineage's counted creatures. The second kernel lets the first cell it reaches whose creature has that generation win an atomic compare-and-swap [src: SimulationStatistics.cuh:185,202-208] [src: StatisticsKernels.cu:190-193].
- Which cell of which top-generation creature wins is arbitrary and can change at every update. It is not the head cell and not the largest creature.
- The id is valid at the moment of the statistics update. The cell can die before the client inspects it; `inspect_objects` then finds nothing. Treat a miss as normal.
- The tool description calls it the cell of the lineage's "most advanced creature" [schema]; in code "most advanced" means only "highest generation".
- It is a string because ids are 64-bit and can exceed JavaScript's exact integer range. Sample values are around 1.8e10 [sample: get_statistics.json].

### 2.5 Refresh interval and staleness

| Fact | Evidence |
|---|---|
| While the simulation runs, a statistics update runs after every time step whose new number is divisible by 10 (`EvolutionStatisticsUpdateInterval = 10`). | [src: SimulationCudaFacade.cu:63,936-938] VERIFIED |
| A batch of manual steps (`step_forward`) forces one update at its end. | [src: SimulationCudaFacade.cu:940-942] [src: source/Engine/Impl/EngineWorker.cpp:232-237] VERIFIED |
| Edits also trigger an update: paste/add data, set data (load, flashback), remove selected objects, change inspected objects, inject genome, selection update, remove selection, colour selection. | [src: SimulationCudaFacade.cu:267,282,290,336,349,392,400,414] (call sites VERIFIED; which action maps to which line from [engine-doc 02]) |
| `get_statistics` reads the cached entry under a mutex. It does not touch the GPU and does not pause the simulation. | [src: McpViewTools.cpp:106] [src: SimulationCudaFacade.cu:482-490] VERIFIED |
| The entry carries no time step. `time_step` in the reply is read separately at call time. | [src: StatisticsEntry.h:35-39] [src: McpViewTools.cpp:130] VERIFIED |
| Before the first update the entry is empty: all counters 0, `lineages` 0, empty array. | [src: SimulationCudaFacade.cu:485-489] VERIFIED |

Consequences for a client:

```ts
// Time step the counters actually describe, while running and with no edits in between:
const statsStep = Math.floor(reply.time_step / 10) * 10;   // INFERRED; reply.time_step is 0..9 steps later
```

- Polling faster than 10 time steps (25 ms at 400 TPS) returns identical counters.
- While paused with no edits, the counters do not change at all; `time_step` stays equal.
- The update that the cached entry comes from is also the one written to the engine's own history (section 8.3).

### 2.6 Number formatting in the JSON text

All tool replies are JSON text produced by `McpJson::serialize`. Doubles are written as follows [src: source/Network/McpJson.cpp:12-24] VERIFIED:

```ts
function serializeDouble(v: number): string {
  if (!Number.isFinite(v)) return "null";
  if (Math.trunc(v) === v && Math.abs(v) < 1e15) return String(BigInt(v));   // whole numbers print as integers
  if (Math.fround(v) === v) return shortestFloat32(v);                        // exactly a float32: short form
  return shortestFloat64(v);
}
```

Effects: an average that is exactly 1.0 arrives as `1` [sample: get_statistics.json]; `tps` 400.0 arrives as `400` [sample: get_time_info.json]; a non-finite double arrives as `null`. A client type must accept `number | null` for doubles if it wants to be strict; no `null` has been observed for these fields. INFERRED for the `null` case.

---

## 3. `get_time_info`

### 3.1 Request

No arguments [schema].

### 3.2 Response

```ts
interface TimeInfo {
  time_step: number;                // uint64
  real_time: string;                // duration string, see 3.4
  running: boolean;
  tps: number;                      // float32, time steps per second, 0 when not running
  speed_limit_tps: number | null;   // integer, null = no limit
  undoable_time_steps: number;      // integer 0..20
  flashback_exists: boolean;
}
```

[src: source/McpTools/Impl/McpTemporalTools.cpp:130-143] [sample: get_time_info.json] VERIFIED. All seven fields are always present.

### 3.3 Fields

| Field | Unit | Exact meaning | Evidence |
|---|---|---|---|
| `time_step` | time steps | Host-side step counter, incremented after each computed step. Saved in the `.sim` file and restored on load, so it continues across sessions. Goes **down** after `step_backward` or `load_flashback`; becomes the file's value after `load_simulation`; 0 in a new simulation. | [src: SimulationCudaFacade.cu:497-511] [src: source/Persister/Interface/SerializerService.cpp:2737] VERIFIED |
| `real_time` | string | Wall-clock time the simulation has spent **running**. See 3.4. | [src: McpTemporalTools.cpp:135] VERIFIED |
| `running` | bool | `isSimulationRunning()`. False while paused, also during `step_forward`. | [src: McpTemporalTools.cpp:136] VERIFIED |
| `tps` | steps/s | Measured speed. See 3.5. | [src: EngineWorker.cpp:638-656] VERIFIED |
| `speed_limit_tps` | steps/s | The speed limit set with `set_speed_limit` (1..1000 through MCP) or in the GUI. `null` when there is no limit. | [src: McpTemporalTools.cpp:132,138] [schema] VERIFIED |
| `undoable_time_steps` | steps | How many single steps `step_backward` can still undo. Each single `step_forward` (count 1) pushes one in-memory snapshot; at most 20 are kept (`MaxNumPreviousTimesteps`). Cleared by `run_simulation`, by a multi-step `step_forward`, by `load_flashback`, and when the simulation is replaced. | [src: source/Engine/Interface/TemporalControlService.h:17] [src: source/Engine/Interface/TemporalControlService.cpp:10-18,35-44,61-69,137-141] [schema: run_simulation, step_forward] VERIFIED |
| `flashback_exists` | bool | True if a flashback snapshot is held in memory. There is only one; loading a simulation creates one automatically. | [src: TemporalControlService.cpp:56-59] [schema: create_flashback] VERIFIED |

### 3.4 `real_time` format and meaning

Format, from `StringHelper::formatIntern` [src: source/Base/StringHelper.cpp:53-86] VERIFIED:

```
real_time := [ MM ":" ] [ DD ":" ] [ HH ":" ] mm ":" ss "." mmm
```

- `mm` (minutes), `ss` (seconds) and `mmm` (milliseconds, 3 digits) are always present.
- `HH` (hours) appears when hours, days or months are non-zero.
- `DD` (days) appears when days or months are non-zero.
- `MM` (months) appears when months are non-zero. A month is `std::chrono::months`, i.e. 2,629,746 seconds (30.436875 days). `DD` is then the remainder in days, 0..30.
- Every part is zero-padded to at least 2 digits.

So the number of colon-separated parts tells the largest unit: 2 parts = `mm:ss.mmm`, 3 = hours first, 4 = days first, 5 = months first. [sample: get_time_info.json] `"01:00:13:16.228"` has 4 parts: 1 day, 0 hours, 13 minutes, 16.228 seconds.

```ts
/** Parses get_time_info.real_time into milliseconds. */
function parseRealTime(s: string): number {
  const [head, ms] = s.split(".");
  const parts = head.split(":").map(Number);            // [..., minutes, seconds]
  const UNIT_S = [1, 60, 3600, 86400, 2629746];         // seconds, minutes, hours, days, months
  let seconds = 0;
  parts.reverse().forEach((v, i) => { seconds += v * UNIT_S[i]; });
  return seconds * 1000 + Number(ms);
}
// parseRealTime("01:00:13:16.228") === 87_196_228
```

Meaning [src: source/Engine/Impl/SimulationFacadeImpl.cpp:39-40,202-215,254-268] VERIFIED:

```ts
// engine side
realTime = storedRealTime + (running ? now - lastRunStart : 0);   // milliseconds
// run_simulation  : lastRunStart = now
// pause_simulation: storedRealTime = realTime; lastRunStart = none
// new simulation  : storedRealTime = 0
```

- It advances only while `running` is true. Time spent paused does not count. Steps computed with `step_forward` add no real time. INFERRED from the code path (only run/pause touch it).
- It is saved in the `.sim` file and restored on load [src: SerializerService.cpp:2738]; restored by flashback and `step_backward` snapshots [src: TemporalControlService.cpp:80,117]; kept across `resize_world` [src: source/McpTools/Impl/McpSimulationTools.cpp:121-130]. So it is the total running time of the world over all sessions, not of this ALIEN process.
- It uses the system clock, so a system clock change while running shifts it. INFERRED.
- Mean speed over the whole life of the world: `time_step / (parseRealTime(real_time) / 1000)` steps per second.

### 3.5 `tps`

[src: EngineWorker.cpp:638-656] VERIFIED:

```ts
// engine thread, after every step of the free-running loop
if (running) {
  if (elapsedMsSinceLastMeasurement > 199) {
    tps = stepsSinceLastMeasurement * 1000 / elapsedMs;   // float32
    restart window;
  }
  stepsSinceLastMeasurement += steps;
} else {
  tps = 0;
}
```

- A windowed average over roughly 200 ms, refreshed about five times per second. Two reads within 200 ms can return the same value.
- 0 whenever the simulation is not running.
- Float; whole values print without decimals (section 2.6). With a speed limit the measured value sits at or just below the limit ([sample: get_time_info.json] shows 400).
- It measures simulation steps only. It says nothing about rendering frame rate.

---

## 4. `get_simulation_info`

### 4.1 Request

No arguments [schema].

### 4.2 Response

```ts
interface SimulationInfo {
  world_width: number;     // integer, world units
  world_height: number;    // integer, world units
  running: boolean;
  time_step: number;       // uint64
  visible_area: {          // the view of the ALIEN window, world units (float32)
    center_x: number;
    center_y: number;
    width: number;
    height: number;
  };
  selection: {
    objects: number;            // selected objects
    energy_particles: number;   // selected energy particles
  };
  colors_by_index: string[];    // 10 strings "#rrggbb", index = customization colour 0..9
}
```

[src: McpViewTools.cpp:81-101,192-201] [sample: get_simulation_info.json] [live] VERIFIED. Live reply while writing:

```json
{"world_width":6800,"world_height":5280,"running":true,"time_step":751266,
 "visible_area":{"center_x":3252.9902,"center_y":2428.3252,"width":7134.86,"height":4948.0454},
 "selection":{"objects":0,"energy_particles":0},
 "colors_by_index":["#3d7bff","#b520ff","#ff20b5","#ff2020","#ff1493","#7b2cbf","#90ff20","#20ff20","#20ffb5","#8f887c"]}
```

### 4.3 Fields

| Field | Unit | Exact meaning | Evidence |
|---|---|---|---|
| `world_width`, `world_height` | world units | Size of the world (`IntVector2D`). Positions run from 0 up to (not including) the size; the world wraps at its edges (see `05-parameters-locations-and-world.md`). Changes only through `resize_world`, `create_simulation` or `load_simulation`. Saved in the `.sim` file. | [src: McpViewTools.cpp:83,92-93] [src: SerializerService.cpp:2741] VERIFIED |
| `running` | bool | Same value as `get_time_info.running`. | [src: McpViewTools.cpp:94] VERIFIED |
| `time_step` | steps | Same counter as in the other two tools, read at call time. | [src: McpViewTools.cpp:95] VERIFIED |
| `visible_area.center_x/center_y` | world units | Centre of the area shown in the ALIEN window. It is the user's camera, not simulation state. Changes when the user pans or zooms and when any client calls `set_view`. | [src: McpViewTools.cpp:192-201] VERIFIED |
| `visible_area.width/height` | world units | Size of the shown area. Can be larger than the world when zoomed out ([live]: width 7134.86 in a 6800-wide world). | [live] VERIFIED |
| `selection.objects` | objects | `numObjects` of the engine's current selection. | [src: McpViewTools.cpp:84,97] VERIFIED |
| `selection.energy_particles` | particles | `numEnergyParticles` of the current selection. | [src: McpViewTools.cpp:97] VERIFIED |
| `colors_by_index` | hex colours | The ten customization colours as currently configured in the parameter `Customization colors` (group `Visualization`), index 0..9, lower-case `#rrggbb`. They are a per-world setting and can differ from ALIEN's defaults ([live] differs from the values in `worlds/stone_pond/Stone_Pond.settings.json`). | [src: McpViewTools.cpp:86-89,98] [src: StringHelper.cpp:148-151] VERIFIED |

Notes:

- Reading the selection runs a GPU kernel synchronously, so this tool is not as free as `get_statistics` [engine-doc 02]. Cost figures are in `09-limits-and-costs.md`.
- `get_selection` returns more about the selection (creatures, centre, velocity); see `01-read-surface.md`.
- What `visible_area` holds in console mode or under `alien-cli --mcp`, where nothing is rendered: UNKNOWN.

### 4.4 Version fields

None of the three tools returns a version. VERIFIED from the reply builders above. The ALIEN version is available in three other places:

| Where | Field | Value seen | Evidence |
|---|---|---|---|
| MCP `initialize` reply | `result.serverInfo.version` (and `protocolVersion`) | `"5.0.0-beta.6"`, protocol `"2025-03-26"` | `docs/web-client/02-mcp-protocol.md`; see `01-read-surface.md` |
| `.settings.json` file | `General.Version` | `"5.0.0-beta.6"` | `worlds/stone_pond/Stone_Pond.settings.json` VERIFIED |
| `.sim` file | first archive value, a version string | not read here | [src: SerializerService.cpp:2754-2758] VERIFIED |

---

## 5. Consistency between the three tools

- `time_step` and `running` come from the same engine calls in all tools, but each tool call is served at a different moment. Three calls in a row while running give three different `time_step` values ([sample] files show 42448146, 42448154, 42448166).
- Only `get_statistics` counters lag (up to 9 steps, section 2.5). `tps` lags up to about 200 ms.
- Detecting that the world was replaced or rewound: there is no session id over MCP (section 8.5). Usable signals: `time_step` lower than the last one seen; `world_width`/`world_height` changed; `created_creatures` of a known lineage lower than before (section 7).

The current dashboard polls `get_statistics` then `get_time_info` and stores `time_step`, `tps`, `cells`, `lineages`, `energy_particles`, `solid_objects`, `total_energy` per row [dashboard: tools/dashboard/server.py:poller]. Its full inventory is in `07-existing-dashboard-inventory.md`.

---

## 6. Lineage semantics

### 6.1 What a lineage id is

- A `uint32` stored on every **creature** struct (`Creature::lineageId`) [src: Entities.cuh:450] VERIFIED. Cells have no lineage id of their own; a cell's lineage is its creature's. Per-object access is through `inspect_objects` (`creature.lineageId`, see `02-object-model.md`).
- It is a label for "close relatives", defined by mutation distance. It is not a species, not a genome id and not a creature id. Two creatures with identical genomes can be in different lineages, and one lineage can hold many different genomes (`genomes` field).
- Host-side descriptions hold it as `int`, default 0 [src: source/Data/Descs.h:591] VERIFIED.

### 6.2 When a creature gets its lineage id

| Event | Resulting lineage id | Evidence |
|---|---|---|
| Offspring built by a constructor | Copy of the parent's id at the moment the offspring struct is cloned. | [src: EntityFactory.cuh:705-718] VERIFIED |
| Creature made by an injector cell | Copy of the injecting creature's id (same clone function). | [src: InjectorProcessor.cuh:73-75] VERIFIED |
| A creature mutates and crosses the threshold | A fresh id from the world's lineage counter (rule below). | [src: source/Engine/Impl/Kernels/MutationProcessor.cuh:2584-2597] VERIFIED |
| Load, paste, flashback | The id stored with the creature is kept. | [src: EntityFactory.cuh:633] [src: source/Engine/Impl/DescConverterService.cpp:940-941,1269-1270] VERIFIED |
| `apply_mass_operations` with `randomize_lineage_ids: true` | Every affected creature gets its own fresh id from the host counter. | [schema] [src: source/Data/MassEditService.cpp:149-154] VERIFIED |
| Creature created by `create_seed` or other creation tools | The description default, 0, unless the tool sets one. No tool code that sets it was found. | [src: Descs.h:591] INFERRED; not observed. UNKNOWN whether all hand-made seeds really share lineage 0. |

The split rule, executed once per creature when it mutates its genome (which happens when it starts to build its first offspring [doc: glossary.md, "Mutation"]):

```cpp
auto delta = accumulatedMutations / max(1, numberOfNodes(genome));   // this mutation, normalised by genome size
creature->accumulatedMutations          += delta;                    // lifetime total, inherited by offspring
creature->accumulatedMutationsInLineage += delta;                    // since the last lineage split, inherited
if (delta > 0) statistics.addMutations(creature->lineageId, delta);  // credited to the OLD lineage
if (creature->accumulatedMutationsInLineage > newLineageThreshold) {
    creature->lineageId = createLineageId();                         // overwrite, nothing else is recorded
    creature->accumulatedMutationsInLineage = 0;
}
```

[src: MutationProcessor.cuh:2584-2597] VERIFIED. `newLineageThreshold` is the parameter `New lineage threshold` in group `Mutations`, default 0.25 [src: source/Data/SimulationParameters.h:129] [doc: glossary.md]; the saved worlds here use 0.25 (`worlds/stone_pond/Stone_Pond.settings.json`).

Consequences:

- The founder of a new lineage is a **living parent**, not a newborn. It moves from the old lineage to the new one in a single step, without being born or dying. Its already-built offspring stay in the old lineage; offspring it builds afterwards are in the new one. VERIFIED from the code above plus the clone rule.
- The counter `accumulatedMutationsInLineage` is inherited, so drift adds up across generations until some descendant crosses the threshold. Lineage count therefore depends directly on the threshold parameter and the mutation rates; changing the threshold changes what "lineage" means from then on.
- The engine does not store the parent lineage, the time step of the split, or the founder. The old id is overwritten in place [src: MutationProcessor.cuh:2595]. See section 8.4.
- Genomes with all mutation probabilities at 0 never split: delta stays 0. A new genome has all main probabilities 0 [doc: glossary.md, "Mutation rates"].

### 6.3 Id ordering

- Fresh ids come from one counter per world, incremented atomically: `createLineageId()` [src: source/Engine/Impl/Kernels/CudaNumberGenerator.cuh:105] VERIFIED.
- Whenever data enters the engine, the counter is raised to at least `max(existing lineage id) + 1` [src: CudaNumberGenerator.cuh:107-111] [src: source/Engine/Impl/Kernels/DataAccessKernels.cu:1053-1069] VERIFIED. So a fresh id is always higher than every id present in the world.
- Therefore, within one world history: **a higher lineage id was founded later.** Ids are ordinal, not timestamps; the gap between two ids is the number of ids handed out in between (each a lineage split or a randomized id), not time steps. VERIFIED for ordering; "gap = number of splits" is INFERRED and is exact only if no ids were randomized or imported.
- Ids are never reused by the engine while the world lives. An id can reappear only through imported or pasted creatures that carry it. INFERRED from the monotonic counter.
- `max(lineage_id seen so far)` is a lower bound for the number of lineages ever founded in this world (lineages that are born and die between two reads are never seen).

### 6.4 What a lineage's numbers do when membership changes

| Situation | Effect on `get_statistics` |
|---|---|
| A lineage's last creature loses its last cell | The lineage disappears from the entry list at the next update. `lineages` drops by 1. Its `created_creatures` is gone from MCP. |
| A parent splits off into a new lineage | Old lineage: `creatures` −1. New lineage appears with `creatures` 1, `created_creatures` 0 (or already counting its first offspring), and an `average_generation` equal to the founder's generation, not 0. |
| A lineage is born and dies within 10 steps | Never visible. |
| A lineage falls out of the top `max_lineages` | Still alive and counted in `lineages`, but no longer listed. A client cannot tell "extinct" from "no longer in the top N" from this tool alone. |

---

## 7. What resets and what survives

"GPU cumulative counters" means `created_creatures` and the three unreturned totals of section 8.1. They live in a GPU table that is zeroed whenever the engine's simulation object is rebuilt [src: source/Engine/Impl/Kernels/SimulationStatistics.cu:5-17] [src: LineageIdMap.cuh:39-45] [src: SimulationCudaFacade.cu:87-94] [src: EngineWorker.cpp:31-37] VERIFIED. Nothing writes that table from the host, so nothing restores it from a file. [engine-doc 02]

| Action | `time_step` | `real_time` | Lineage ids on creatures | Lineage id counter | `created_creatures` | Evidence |
|---|---|---|---|---|---|---|
| `load_simulation` / open a `.sim` | file value | file value | kept (stored per creature) | max existing + 1 | **reset to 0** | [src: SerializerService.cpp:2737-2738] [src: source/Gui/Impl/McpController.cpp:128-133] [src: SimulationFacadeImpl.cpp:25-43]; counter reset to zero then raised [src: SimulationFacadeImpl.cpp:32] [src: DataAccessKernels.cu:1058-1069] VERIFIED |
| `create_simulation` (new, empty) | 0 | 0 | none | 0 | 0 | [src: SimulationFacadeImpl.cpp:25-43] VERIFIED |
| `resize_world` | kept | kept | kept | max existing + 1 | **reset to 0** | [src: McpSimulationTools.cpp:111-137] VERIFIED |
| `apply_mass_operations` on the whole world | kept | kept | kept, or all new with `randomize_lineage_ids` | raised | **reset to 0** | [engine-doc 02] (not re-verified at beta.6) |
| `mass_edit_genomes` | kept | kept | kept | kept | kept | [engine-doc 02] (not re-verified at beta.6) |
| `load_flashback`, `step_backward` | restored (goes down) | restored | restored with the snapshot | not lowered | **kept, not rolled back** (still contains births from the discarded future) | [src: TemporalControlService.cpp:86-124] VERIFIED; counter not lowered because `adaptMaxIds` only raises [src: CudaNumberGenerator.cuh:107-111] |
| Paste, create, delete, edit | kept | kept | per section 6.2 | raised if needed | kept | [engine-doc 02] |
| Pause / run | kept | stops / continues | kept | kept | kept | VERIFIED (section 3.4) |
| Restart of ALIEN | from the autosave or opened file | from file | kept | max existing + 1 | **reset to 0** | same as load; autosave on exit [doc: files.md] |

Also on load: a flashback is created automatically [schema: create_flashback]; `undoable_time_steps` returns to 0 because step snapshots of another session are dropped [src: TemporalControlService.cpp:137-141].

Other loss of cumulative values, without any user action [src: SimulationStatistics.cu:45-49] [src: SimulationStatistics.cuh:277-292] VERIFIED: when more than 131,072 lineage ids have accumulator entries, the engine garbage-collects and keeps only lineages alive at that update. This affects only extinct lineages, which MCP no longer reports anyway.

Client rule for any cumulative counter:

```ts
/** Running total that survives engine resets. prev/curr are created_creatures of the same lineage_id. */
function accumulate(total: number, prev: number | undefined, curr: number): number {
  if (prev === undefined) return total + curr;        // first sight: curr may already be > 0
  if (curr < prev) return total + curr;               // counter was reset: count from 0 again
  return total + (curr - prev);
}
```

After `load_flashback` the counter is higher than the restored world justifies; a client that wants births "since the flashback" must take a new baseline when it sees `time_step` go down.

---

## 8. NOT AVAILABLE TODAY: data the engine holds but MCP does not return

Everything in this section exists inside ALIEN `v5.0.0-beta.6` and is used by its own Statistics window, but **no MCP tool returns it**. It is listed so the redesign can reserve places for it. Getting it requires a change to ALIEN (a fork or an upstream change; see `docs/web-client/07-engine-source-and-forking.md` in the main checkout), or, for a small part, reading save files (section 9).

### 8.1 Per-lineage fields dropped by `get_statistics` — NOT AVAILABLE TODAY

The engine struct, complete [src: StatisticsEntry.h:16-33] VERIFIED:

```ts
/** Engine LineageStatisticsEntry. Fields marked (MCP) are returned today, directly or as an average. */
interface EngineLineageEntry {
  lineageId: number;               // (MCP) lineage_id
  colorBitset: number;             // NOT AVAILABLE TODAY
  numCreatures: number;            // (MCP) creatures
  numGenomes: number;              // (MCP) genomes
  sumCreatureCells: number;        // (MCP) only as average_cells_per_creature
  sumCreatureGenerations: number;  // (MCP) only as average_generation
  sumGenomeNodes: number;          // (MCP) only as average_genome_nodes
  sumMutationRates: number;        // NOT AVAILABLE TODAY
  sumCreatureEnergy: number;       // NOT AVAILABLE TODAY
  representativeCellId: bigint;    // (MCP) representative_cell_id
  numCreatedCreatures: bigint;     // (MCP) created_creatures
  totalMutations: number;          // NOT AVAILABLE TODAY
  totalAttackedEnergy: number;     // NOT AVAILABLE TODAY
  totalMuscleActivity: number;     // NOT AVAILABLE TODAY
}
```

| Engine field | Kind | Unit | Exact meaning | Evidence |
|---|---|---|---|---|
| `colorBitset` | snapshot | 10-bit mask | Bit *i* is set if any node of any counted genome of the lineage has customization colour *i*. From genome node colours, not from cell colours. | [src: StatisticsKernels.cu:179-187] [src: SimulationStatistics.cuh:194] VERIFIED |
| `sumMutationRates` | snapshot | probability, summed over genomes | Sum over the lineage's counted genomes of each genome's mean mutation probability. The mean is over 27 probabilities: for both variants of neuron, connection, cell-type-property, geometry and constructor mutations (10), plus cell-type-mode, cell-type, customization (genome and node), void, extend-gene, add-node, trim-gene, delete-node, copy-node-section, move-node-section, roll-out-gene, compact-gene, add-gene, duplicate-gene, delete-gene, swap-gene (17). Divide by `numGenomes` for the lineage's average mutation rate. | [src: StatisticsKernels.cu:11-44,187] VERIFIED |
| `sumCreatureEnergy` | snapshot | energy units | Sum of `objectEnergy()` (section 2.3) over every cell that belongs to a creature of the lineage. | [src: StatisticsKernels.cu:190-191] VERIFIED |
| `totalMutations` | cumulative | normalised mutation amount | Sum of `delta` from section 6.2 over all mutation events credited to the lineage. Roughly "fractions of a genome changed". The mutation that founds a new lineage is credited to the old one. | [src: MutationProcessor.cuh:2588-2593] VERIFIED |
| `totalAttackedEnergy` | cumulative | energy units | Energy that attacker cells of the lineage actually took, summed per attacker execution when above `NEAR_ZERO`. Covers eating free cells as well as attacking creatures. It is energy, not a number of attacks, and nothing is recorded on the victim side. | [src: source/Engine/Impl/Kernels/AttackerProcessor.cuh:175-177] VERIFIED; free-cell coverage from [engine-doc 02] |
| `totalMuscleActivity` | cumulative | velocity change (world units per step, summed) | Sum of the lengths of the velocity changes that muscle cells of the lineage caused. | [src: source/Engine/Impl/Kernels/MuscleProcessor.cuh:560,682] VERIFIED |

The cumulative three reset exactly like `created_creatures` (section 7).

Also not returned:

| Data | Why it matters | Evidence |
|---|---|---|
| Lineage entries beyond the 100 largest | Exact creature total, exact diversity indices and full extinction tracking need all entries. The engine has all of them in the cached entry. | [src: McpViewTools.cpp:25,112] VERIFIED |
| The raw sums | Returned only as averages (recoverable, section 2.4.3). | VERIFIED |
| Highest generation per lineage (`maxCreatureGeneration`) | Computed on the GPU to pick the representative cell, never copied to the host. Today's workaround: inspect the representative cell; its creature's `generation` **is** the lineage maximum at that update. | [src: SimulationStatistics.cuh:74,185,205] VERIFIED |
| Total number of creatures | Not a field. The GUI computes it as the sum of `numCreatures` over all entries. Over MCP it is exact only when `lineages <= max_lineages` (at most 100). `summarize_genomes` gives a count at higher cost (`06-genome-queries.md`). | VERIFIED |

### 8.2 Values the GUI derives from those fields — NOT AVAILABLE TODAY

The Statistics window's lineage table shows ten metrics per lineage. Those that need unreturned fields [engine-doc 02, GUI code not re-verified at beta.6]; the list of plots is confirmed by [doc: evolution.md]:

| GUI metric | Formula | Available over MCP? |
|---|---|---|
| Creatures | `numCreatures` | yes |
| Avg cells | `sumCreatureCells / numCreatures` | yes |
| Avg nodes | `sumGenomeNodes / numGenomes` | yes |
| Avg generation | `sumCreatureGenerations / numCreatures` | yes |
| Avg mutation rate | `sumMutationRates / numGenomes` | NOT AVAILABLE TODAY |
| Internal energy (per lineage) | `sumCreatureEnergy` | NOT AVAILABLE TODAY |
| Created / 1K steps | Δ`numCreatedCreatures` / Δsteps × 1000 | yes, from two polls |
| Mutations / 1K steps | Δ`totalMutations` / Δsteps × 1000 | NOT AVAILABLE TODAY |
| Avg attacks / 1K steps | Δ`totalAttackedEnergy` / Δsteps × 1000 / `numCreatures` | NOT AVAILABLE TODAY |
| Avg muscles / 1K steps | Δ`totalMuscleActivity` / Δsteps × 1000 / `numCreatures` | NOT AVAILABLE TODAY |

### 8.3 The engine's statistics history — NOT AVAILABLE TODAY over MCP (partly readable from `.sim`, section 9)

The engine keeps a long-term history, fed by every statistics update [src: SimulationCudaFacade.cu:474] and exposed inside the app as `SimulationFacade::getStatisticsHistory()` [src: source/Engine/Interface/SimulationFacade.h:115] VERIFIED. No MCP tool returns it; the only MCP code touching it copies it across `resize_world` [src: McpSimulationTools.cpp:121,129].

```ts
/** Engine StatisticsHistoryData. */
interface EngineStatisticsHistory {
  /** Overall timeline. Each sample holds one bucket per colour bitset (a lineage is in exactly one bucket). */
  colors: Array<{
    timestep: number;                         // double, mean time step of the averaged raw samples
    systemClock: number;                      // double, wall clock, whole seconds since the Unix epoch
    data: Record<number /*colorBitset*/, HistoryMetrics>;
  }>;
  /** One timeline per lineage that is alive now. */
  lineages: Record<number /*lineageId*/, Array<{
    timestep: number;
    systemClock: number;
    data: HistoryMetrics & { colorBitset: number; representativeCellId: bigint };
  }>>;
}

/** The 11 metric columns, all doubles. */
interface HistoryMetrics {
  numCreatures: number; numGenomes: number;
  sumCreatureCells: number; sumCreatureGenerations: number; sumGenomeNodes: number;
  sumMutationRates: number; sumCreatureEnergy: number;
  numCreatedCreatures: number; totalMutations: number; totalAttackedEnergy: number; totalMuscleActivity: number;
}
```

[src: source/Data/DataPointCollection.h:9-56] [src: source/Engine/Interface/StatisticsConverterService.cpp:14,35] VERIFIED.

| Property | Value | Evidence |
|---|---|---|
| Samples per timeline | At most 1000. When exceeded, neighbouring pairs are averaged and the sampling interval doubles. | [src: source/Engine/Impl/StatisticsService.cu:13,155-168] VERIFIED |
| Initial sampling interval | 10 time steps, per timeline (a young lineage is sampled densely). | [src: source/Engine/Impl/StatisticsService.cuh:26,31] VERIFIED |
| Sample values | Means of the raw samples in the interval, not instantaneous values. | [engine-doc 02] |
| Extinct lineages | Their timelines are **erased** when the lineage is missing from an update. The history holds only living lineages. | [src: StatisticsService.cu:69-77] VERIFIED |
| Overall cumulative values | Kept non-decreasing by adding back the last values of extinct lineages. | [src: StatisticsService.cuh:52] [engine-doc 02] |
| Time going backwards | Samples at or after the restored time step are erased. | [src: StatisticsService.cu:83-100,179] VERIFIED |
| Not in the history at all | Object counts, energy particle count, `totalInternalEnergy`, external energy, TPS, real time. | [src: DataPointCollection.h:9-56] VERIFIED |

Because the engine's history has no world totals and forgets extinct lineages, a dashboard that wants those over time must record them itself from polls, as the current one does.

### 8.4 Things the engine does not record at all — NOT AVAILABLE, even with a fork of the MCP layer

These would need new engine (GPU kernel) code. Listed so the redesign does not plan for them as "just unexposed". [docs/web-client/07-engine-source-and-forking.md in the main checkout]; the lineage rows VERIFIED above.

| Wanted | State in the code |
|---|---|
| Parent lineage of a lineage, time step of its founding, its founder | Not stored. The id is overwritten in place [src: MutationProcessor.cuh:2595]. Only ordering by id is known (section 6.3). |
| Deaths, death causes, per lineage or world | No counter. Estimates only (`08-derived-metrics.md`). |
| Kills, bite counts, victim lineage | Only the attacker-side energy total (8.1). |
| Births by injection | Not counted anywhere [src: InjectorProcessor.cuh:73-75]. |
| Flows into and out of the external energy pool | Only the level is visible, as a parameter. |

Per-creature fields that partly make up for this (`ancestorId`, `generation`, `accumulatedMutations`, `accumulatedMutationsInLineage`) are available through `inspect_objects`; see `02-object-model.md`.

### 8.5 Other host values with no MCP field — NOT AVAILABLE TODAY

| Value | Meaning | Evidence |
|---|---|---|
| Session id | Integer that goes up on every new/loaded/resized simulation. Would be the clean "world was replaced" signal. | [src: SimulationFacadeImpl.cpp:42,45-48] [src: SimulationFacade.h:26] VERIFIED |
| Next lineage id / next entity id | The id counters (`Ids{entityId, lineageId}`). The lineage counter equals the number of ids ever issued in this world history (plus imports). | [src: source/Base/Ids.h:5-9] [src: SimulationCudaFacade.cu:299-302] VERIFIED |
| Time step of the cached statistics entry | Not stored even in the engine (section 2.5). | VERIFIED |
| Real time as a number | Only the formatted string is returned; parse it (section 3.4). | VERIFIED |

---

## 9. Save files as a second data source

Three file kinds matter here [doc: files.md]:

| File | Written by | Contents | Readable offline today? |
|---|---|---|---|
| `*.sim` | GUI save, autosave, save on exit, MCP `save_simulation`, `alien-cli -o` | The complete simulation | Only by ALIEN itself (binary) |
| `*.settings.json` | GUI parameter window, MCP `save_parameters` | Simulation parameters, layers, radiation sources | **Yes**, plain JSON |
| `*.genome` | Genome editor, MCP `save_genome` | One genome | Binary; see `06-genome-queries.md` |

A `.settings.json` is **not** written automatically next to a `.sim`. The ones in `worlds/` were saved separately with `save_parameters` [src: source/McpTools/Impl/McpParameterTools.cpp:39,188-192] VERIFIED.

### 9.1 `.sim`

Container [src: SerializerService.cpp:1872-1890,2754-2758] VERIFIED: one zstd-compressed stream holding a cereal portable-binary archive. First value: the program version string. Then one `SimulationDesc`:

```ts
/** Engine SimulationDesc as saved. Numbers are the serialization ids. */
interface SimFile {
  version: string;                 // first archive value, e.g. "5.0.0-beta.6"
  timestep: bigint;                // id 100. uint64, default 0
  realTime: number;                // id 101. milliseconds, default 0
  zoom: number;                    // id 102. float, view zoom, default 4.0
  center: { x: number; y: number };// id 103. view centre, default (500, 500)
  worldSize: { x: number; y: number }; // id 104. int, default (1000, 1000)
  simulationParameters: string;    // id 106. Parameters encoded as one string (id 0 inside)
  content: ContentDesc;            // id 107. All objects, energy particles, creatures, genomes
  statistics: EngineStatisticsHistory; // id 105. See 9.1.1
}
```

[src: SerializerService.cpp:2684-2748] [src: Descs.h:666-675] VERIFIED. Members equal to their default are not written (the scope writes a member against a default value). INFERRED from `addMember(id, value, default)`.

What a `.sim` gives that MCP cannot:

| Data | Note |
|---|---|
| Every creature with its `lineageId`, `generation`, `ancestorId`, mutation totals; every genome; every object | Complete census, no top-100 cap. The same data `find_objects`/`inspect_objects` return piecewise (`02-object-model.md`). |
| The statistics history (8.3) | Per-lineage and per-colour-bucket time series including the five metrics MCP drops. |
| `realTime` as milliseconds, view zoom and centre | |
| External energy pool level at save time | Inside the encoded parameters. |

What a `.sim` does **not** contain [src: SerializerService.cpp:2684-2748] VERIFIED by the member list: the GPU cumulative counters as such (only their sampled history), the cached statistics entry, world object counts over time, TPS, the session id, the id counters (they are rebuilt from the content on load), the flashback and the step-undo snapshots.

#### 9.1.1 Statistics history inside a `.sim`

| Serialization id | Content | Type on disk | Evidence |
|---|---|---|---|
| History 0 | overall timeline | | [src: SerializerService.cpp:2235,2670] VERIFIED |
| History 1 | map lineage id → lineage timeline | | [src: SerializerService.cpp:2236,2671] VERIFIED |
| Timeline 1, 2 | `timestep[]`, `systemClock[]` | double arrays | [src: SerializerService.cpp:2238-2239,2636-2637,2651-2652] VERIFIED |
| Overall 16, 17 | de-duplicated colour timelines and the colour bitsets sharing each | | [src: SerializerService.cpp:2241-2242,2638-2639] VERIFIED |
| Lineage 3, 4 | `colorBitset[]`, `representativeCellId[]` | uint32, uint64 arrays | [src: SerializerService.cpp:2256-2257,2653-2654] VERIFIED |
| Lineage 5..15 | numCreatures, numGenomes, sumCreatureCells, sumCreatureGenerations, sumGenomeNodes, sumMutationRates, sumCreatureEnergy, numCreatedCreatures, totalMutations, totalAttackedEnergy, totalMuscleActivity | float arrays [engine-doc 02] | [src: SerializerService.cpp:2258-2268,2325-2335] VERIFIED (ids and order) |

Limits:

- Only the **250 largest** lineage timelines are saved (`MaxSavedLineages`), by creature count in the saved content, ties to the lower id. The overall timeline is saved in full [src: SerializerService.cpp:2533-2579,2696-2704] VERIFIED.
- Metric columns stored as 32-bit floats lose integer precision above 16,777,216 [engine-doc 02]. INFERRED.
- Extinct lineages are not in it (8.3).

#### 9.1.2 Reading a `.sim` outside ALIEN — NOT AVAILABLE TODAY

No reader exists in this repo and none ships with ALIEN except ALIEN itself. A reader needs zstd, cereal's portable-binary layout and ALIEN's own id-tagged member scheme. Facts that make a partial reader realistic:

- The version string and the scalar attributes (ids 100..104: time step, real time, zoom, centre, world size) come first, before parameters and content. ALIEN's own file browser reads version, time step and world size without parsing the rest [src: SerializerService.cpp:2778-2811] VERIFIED.
- `alien-cli -i in.sim -o out.sim -t N` loads, steps and saves a file without a window [doc: files.md]. It does not convert to a readable format.

Cheap offline facts available without parsing: autosaves are named `save_<time step>` [doc: files.md], so the file name gives the time step; GUI saves have a JPG picture and a text description of the same name next to them [doc: files.md].

### 9.2 `.settings.json`

Plain JSON written by `SerializerService::serializeSettings` [src: SerializerService.cpp:2218-2221]. **Every leaf value is a string**, including numbers and booleans. Shape, from `worlds/stone_pond/Stone_Pond.settings.json` VERIFIED:

```ts
interface SettingsFile {
  General: { Version: string };                    // "5.0.0-beta.6"
  "Simulation parameters": {
    "Number of layers": string;                    // "14"
    "Number of sources": string;                   // "7"
    "Layer order number": Record<`Index ${number}`, string>;
    "Source order number": Record<`Index ${number}`, string>;
    "Object color transition rules": { Enabled: string; [param: string]: unknown };
    /** Every other key is a parameter group, named as in list_parameter_groups. */
    [group: string]: Record<string /*parameter name*/, ParameterEntry> | unknown;
  };
}

/** Keyed by location: "Base", "Layer 0".., "Source 0".. (only the locations where the parameter exists). */
type ParameterEntry = Record<"Base" | `Layer ${number}` | `Source ${number}`, LocationValue>;

type LocationValue =
  | { Value: string; Enabled?: string }                       // scalar; Enabled:"false" = layer does not override
  | { Value: { X: string; Y: string } }                       // 2-D vector
  | Record<`Color ${number}`, string>                          // one value per customization colour 0..9
  | Record<`Color ${number}`, { R: string; G: string; B: string }>;  // colour list, components 0..1
```

Real leaves:

```json
"Mutations":            { "New lineage threshold":  { "Base": { "Value": "0.25000000" } } }
"Guided energy supply": { "External energy amount": { "Base": { "Value": "1254120.00000000" } } }
"Guided energy supply": { "Backflow": { "Base": { "Color 0": "0.89999998", "Color 1": "0.89999998" } } }
"Location":             { "Position (x,y)": { "Layer 0": { "Value": { "X": "3400.00000000", "Y": "2640.00000000" } } } }
"Physics: Motion":      { "Friction": { "Base": { "Value": "0.00100000" }, "Layer 0": { "Value": "0.00000000", "Enabled": "false" } } }
"General":              { "Project name": { "Base": { "Value": "Stone Pond" } } }
```

Groups present in that file (29 keys under `Simulation parameters`): the four structural keys above, then `General`, `Visualization`, `Guided energy supply`, `Location`, `Shape`, `Force field`, `Physics: Motion`, `Physics: Thresholds`, `Radiation`, `Cell life cycle`, `Cell construction`, `Mutations`, four `Meta-mutations: ...` groups, `Cell type: Attacker/Digestor/Defender/Injector/Muscle/Sensor/Reconnector/Detonator`, `Object color transition rules`. The full parameter catalogue is in `05-parameters-locations-and-world.md`.

What a `.settings.json` gives for this document's topics:

| Data | Path | Note |
|---|---|---|
| ALIEN version that wrote it | `General.Version` | |
| World/project name | `Simulation parameters.General.Project name.Base.Value` | Not returned by any of the three tools here |
| External energy pool level **at save time** | `...Guided energy supply.External energy amount.Base.Value` | A snapshot, not live. The live value is read with `get_parameters`. |
| Lineage threshold | `...Mutations.New lineage threshold.Base.Value` | Defines what a lineage is (6.2) |
| Customization colours | `...Visualization.Customization colors.Base.Color N.{R,G,B}` | Floats 0..1; `get_simulation_info.colors_by_index` is the live version as hex |
| Layer and source positions at save time | `...Location.Position (x,y)` | |

What it does not contain: world size, time step, real time, any object, creature, lineage or statistic. VERIFIED by the key list above.

---

## 10. Quick derivations (definitions only; formulas and caveats live in `08-derived-metrics.md`)

```ts
// Inputs: s = Statistics, t = TimeInfo, i = SimulationInfo, prev = earlier poll of the same world.
const entities        = s.solid_objects + s.fluid_objects + s.free_cells + s.cells + s.energy_particles;
const worldArea       = i.world_width * i.world_height;
const cellDensity     = s.cells / worldArea;
const totalEnergy     = s.total_energy + externalEnergy;          // externalEnergy from get_parameters, see 05
const creaturesExact  = s.lineages <= s.largest_lineages.length
                        ? sum(s.largest_lineages.map(l => l.creatures)) : undefined;   // otherwise a lower bound
const topShare        = creaturesExact ? s.largest_lineages[0].creatures / creaturesExact : undefined;
const cellsInLineage  = (l: LineageSummary) => l.average_cells_per_creature * l.creatures;
const birthsPer1k     = (l: LineageSummary, p: LineageSummary) =>
                        l.created_creatures >= p.created_creatures
                          ? (l.created_creatures - p.created_creatures) / (s.time_step - prev.time_step) * 1000
                          : undefined;                              // reset between polls
const meanTpsLifetime = s.time_step / (parseRealTime(t.real_time) / 1000);
const newestLineageId = Math.max(...s.largest_lineages.map(l => l.lineage_id));   // only among those listed
```

---

## 11. Open points

| # | Question | Status |
|---|---|---|
| 1 | Do creatures made with `create_seed` (and other creation tools) all start in lineage 0? | INFERRED from the description default; not observed. A read of `inspect_objects` on a fresh seed would settle it. |
| 2 | Exact kernel order of mutation and construction within one step at beta.6 (decides which lineage gets the first `created_creatures` after a split). | Taken from [engine-doc 02], written against a later commit. |
| 3 | Which whole-world tools rebuild the engine object at beta.6 besides load, new and `resize_world`. | `apply_mass_operations` and `mass_edit_genomes` rows in section 7 not re-verified at beta.6. |
| 4 | Contents of `visible_area` in console mode and under `alien-cli --mcp`. | UNKNOWN |
| 5 | Whether entity ids (and so `representative_cell_id` values) are preserved across save and load. | UNKNOWN; lineage ids are (section 7). |
| 6 | On-disk type of the history metric columns (float) and the 16,777,216 precision limit. | From [engine-doc 02]; ids and order verified, element type not re-read. |
| 7 | Format of the encoded parameter string inside a `.sim` (id 106). | UNKNOWN; produced by `SettingsParserService::encodeSimulationParametersToString` [src: SerializerService.cpp:2714]. |
