# Building a web client for ALIEN, from scratch

These documents describe everything you need to build a web page that shows a running
[ALIEN](https://github.com/chrxh/alien) simulation: how to talk to ALIEN, what data it gives,
how to turn that into useful numbers, what it can't tell you, and a spec for the page itself.

They assume nothing from this repo's existing dashboard. Where the dashboard already solved a
problem, the docs explain the method so you can rebuild it.

All examples were captured from the live Stone Pond world on 2026-12-03
(ALIEN `5.0.0-beta.6`, MCP protocol `2025-03-26`).

## Read in this order

| # | Document | What's in it |
|---|---|---|
| 1 | [01-architecture.md](01-architecture.md) | The three pieces (ALIEN, backend, page), why the browser can't talk to ALIEN directly, polling cadences, storage, hosting |
| 2 | [02-mcp-protocol.md](02-mcp-protocol.md) | How to connect to ALIEN's MCP server: JSON-RPC handshake, calling tools, parsing replies, images, errors. Minimal clients in TypeScript and Python |
| 3 | [03-data-reference.md](03-data-reference.md) | Every read tool: arguments, real responses, field meanings, timing |
| 4 | [04-derived-metrics.md](04-derived-metrics.md) | Recipes: diets, map zones, births and generations per hour, bites, energy split, booms and die-offs, family profiles, colours |
| 5 | [05-limits-and-gotchas.md](05-limits-and-gotchas.md) | What ALIEN can't tell you, side effects of reading, performance, coordinate and unit conventions |
| 6 | [06-web-page-spec.md](06-web-page-spec.md) | The page: sections, the backend API it calls, payload shapes, refresh rates, empty and offline states |

## Reference files

- [alien-mcp-tools.json](alien-mcp-tools.json): the full `tools/list` reply, all 76 tools with
  their JSON schemas. This is the authoritative list of arguments.
- [samples/](samples/): real responses for every read tool used here (image data truncated).

## The rule

The backend reads from ALIEN. The browser reads from the backend. ALIEN's port (8765) is never
exposed beyond `127.0.0.1`. The same server that answers `get_statistics` also answers
`delete_selection`, `load_simulation` and `set_parameters`, with no authentication.
