# 5. Limits and gotchas

## What ALIEN can't tell you

| Wanted | Why not | Best stand-in |
|---|---|---|
| Deaths, kills | No event log. Cell `event`/`eventPos` fields are unreliable. ~95% of animal cells are gone within one real minute anyway, so a vanished victim proves nothing | Bites caught in the act; collapses in family counts |
| Births as events | No event log | Births per hour from `created_creatures` (top 100 families only) |
| Push / subscriptions | Request–reply only; `listChanged: false` | Poll on fixed cadences |
| Every cell, every few seconds | `find_objects` caps at 500 results and radius 200; a full world is 3,000–4,000 calls and minutes long, stale before it ends | Pictures for the look, counts for numbers, scans every 10 min |
| Paths of creatures | Ids are stable, but following many costs one `inspect_objects` per 20 ids per tick | Follow a handful on request |
| Counts of all families | `get_statistics` returns at most 100 | `summarize_genomes` per family, or "Largest lineages" from a broad filter |
| History | ALIEN keeps none you can read | Your own store |
| Creature count in vitals | `get_statistics` has cells, not creatures | `summarize_genomes()` first number |

## Side effects of reading

- **Console line per call.** ALIEN logs every MCP request in its console window. Scans produce
  thousands of lines.
- **`find_objects` replaces ALIEN's selection** with its search square. If someone is working in
  ALIEN during a scan, their selection jumps. Call `clear_selection` after.
- **`take_screenshot` with view arguments** briefly renders that area and restores ALIEN's view.
  Harmless, but noticeable if you're watching ALIEN while viewers request zooms.
- **Simulation speed.** Not measured. Heavy back-to-back scans may slow the simulation; space them
  out and watch `tps` before adding more.
- **Don't** use ALIEN's console mode or relaunch ALIEN by automation; on this install that crashed
  ALIEN before.

## Performance numbers (2026-12-03)

| Call | Time |
|---|---|
| `get_statistics`, `get_time_info`, `list_locations`, `get_parameters`, `find_objects`, `inspect_objects` | 5–45 ms |
| `take_screenshot` 1024 × 795 | ~240 ms, ~140 KB |
| `summarize_genomes` | 350–460 ms (depends on filter, not result size) |

Rule of thumb: keep steady-state load under ~10 calls per second.

## Conventions

- **Coordinates**: world units, origin top-left, x right, y down, same as the screenshots. An SVG with
  `viewBox="0 0 <world_width> <world_height>"` and `preserveAspectRatio="none"` laid over a
  whole-world screenshot lines up exactly.
- **World wraps around**: ALIEN worlds are toroidal. Things leaving the right edge come back on the left.
  Don't draw lines across the whole map for wrap-around movement.
- **Velocity** is world units per time step. Units per real second = velocity × TPS.
- **Time**: `time_step` is the simulation clock; store wall-clock `t` alongside it. Charts usually want
  wall-clock time; "generations per hour" also needs it.
- **Ids are 64-bit**: keep them as strings in JSON and JavaScript.
- **Lineage ids are integers** (small enough for JS numbers), cell/creature/genome ids are strings.
- **Energy** has no physical unit; compare it only with itself.
- **Colours** are indices 0–9; meaning (plant, seeded species) is a convention of the world.
- **`summarize_genomes` text** may change wording between ALIEN versions. Keep the parser in one place
  and fail loudly ("unexpected reply") instead of returning zeros.
- **World replaced**: if `time_step` goes backwards, another world was loaded. Start a new series.
