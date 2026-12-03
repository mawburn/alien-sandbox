# 1. Architecture

```
┌──────────────┐  JSON-RPC over HTTP   ┌────────────────────────┐   HTTP / files   ┌──────────────┐
│ ALIEN        │ ◀──────────────────── │ Backend                │ ◀─────────────── │ Web page     │
│ (GPU sim)    │   127.0.0.1:8765/mcp  │  collector + store     │   read-only GET  │ (browser)    │
│ MCP server   │ ───────────────────▶  │  + read-only API       │ ───────────────▶ │              │
└──────────────┘                       └────────────────────────┘                  └──────────────┘
   same PC only                          same PC as ALIEN                            anywhere
```

## Why there must be a backend

1. **No CORS.** ALIEN's MCP server answers a browser preflight (`OPTIONS /mcp`) with
   `404 Not Found` and sends no `Access-Control-Allow-Origin` header. Browsers send a preflight
   for any `POST` with `Content-Type: application/json`, so a page cannot call ALIEN, not even a page
   served from `localhost`.
2. **It is not read-only.** 76 tools, most of which change or replace the world. No login. Anything
   that can reach port 8765 can delete the simulation.
3. **It listens on localhost only.** A page served from the internet could not reach it anyway.
4. **One reader, many viewers.** Some reads are slow (0.35 s) or heavy (thousands of requests per
   scan). The backend reads once on a schedule and serves everyone the same result.
5. **ALIEN has no history.** It only knows "now". Charts over time need a store.

## The three jobs of the backend

### Collector
A loop (or several, one per cadence) that calls ALIEN tools and records the results. Run each
cadence on its own timer or thread so a slow scan never delays the 10-second vitals.

| Cadence | Calls | Cost per round |
|---|---|---|
| every 10 s | `get_statistics`, `get_time_info` | 2 calls, ~30 ms |
| every 15 s | `list_locations` | 1 call, ~25 ms |
| every 30 s | `take_screenshot` (whole world) | 1 call, ~240 ms, ~140 KB JPEG |
| every 60 s | diet counts: ~9 `summarize_genomes` | ~3.5 s |
| every 5 min | zone grid (≤96 `summarize_genomes`), family profiles (~30 calls), palette | ~40 s |
| every 3–10 min | optional scans: bites, energy (thousands of `find_objects`/`inspect_objects`) | 1–5 min |
| on start | `get_simulation_info`, `read_documentation`, `list_parameter_groups` | once |

Timings measured on 2026-12-03 at ~420 time steps per second with ~59,000 cells.

### Store
- **Time series** (one row per 10 s reading): an append-only CSV or SQLite table. ~100 KB per day.
- **Latest snapshots** (diet counts, zones, families, last scan): JSON files or rows, overwritten.
- **Event log** (booms, collapses): append-only JSON or table.
- **Latest pictures**: keep in memory and on disk.

SQLite is the easy default: one file, survives restarts, handles range queries for charts.

### Read-only API
A handful of `GET` endpoints the page polls. See [06-web-page-spec.md](06-web-page-spec.md) for the
contract. The page never sends anything that reaches ALIEN except, optionally, a zoom request,
which the backend clamps, caches and rate-limits.

## Language choices

Anything that can make HTTP requests works. The MCP protocol is plain JSON over HTTP (see
[02-mcp-protocol.md](02-mcp-protocol.md)), so no MCP SDK is needed.

- **Python**: standard library only is enough (`urllib`, `http.server`, `sqlite3`, `threading`).
- **Node/TypeScript**: `fetch` + any HTTP framework (Hono, Express, Fastify) + `better-sqlite3`.
- **Frontend**: any. Charts need time series and line/area charts; maps need an image with an SVG
  overlay in world coordinates (`viewBox="0 0 6800 5280"`).

## Hosting

| Option | How | Good | Bad |
|---|---|---|---|
| Local only | backend serves the page on `127.0.0.1` | simplest | only you, only at this PC |
| Tunnel | Cloudflare Tunnel or Tailscale Funnel to the backend's port (never 8765), with a login in front | live zooms keep working | down when the PC sleeps; outsiders reach your PC |
| Push to static hosting | backend uploads JSON + JPEG files every 10–30 s; page is static | nothing inbound to your PC, scales freely, last data stays up when ALIEN is off | no on-demand zooms; pre-render instead |
| Live relay | backend holds a WebSocket to a small cloud server that fans out | sub-second updates | a server to run |

Start local. The API contract in doc 6 works for all four; only the transport changes.

## Failure handling

- ALIEN closed or restarting: calls fail with connection refused. Mark status `alien_offline`, keep
  serving the last good data with its timestamp, retry every poll.
- Simulation paused: `running: false` in `get_time_info`. Time step stops; counts are still valid.
- World replaced (`load_simulation` by someone): `time_step` jumps backwards or lineage ids all
  change. Detect a backwards `time_step` and start a new series segment instead of drawing a line
  between worlds.
