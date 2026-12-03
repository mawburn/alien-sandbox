# 2. Talking to ALIEN's MCP server

ALIEN embeds an MCP (Model Context Protocol) server. MCP is JSON-RPC 2.0 over HTTP. You don't need
an MCP library; three kinds of POST cover everything.

| | |
|---|---|
| Endpoint | `http://127.0.0.1:8765/mcp` (enable it in ALIEN; port configurable there) |
| Method | `POST`, one JSON-RPC message per request |
| Request headers | `Content-Type: application/json`, `Accept: application/json, text/event-stream` |
| Reply | `Content-Type: application/json` (seen in practice); be ready for `text/event-stream` too |
| Session | ALIEN `5.0.0-beta.6` returns **no** `Mcp-Session-Id` header. If a future version does, send it back on every later request |
| Server info | `{"name":"alien","version":"5.0.0-beta.6"}`, protocol `2025-03-26` |
| CORS | none (preflight returns 404): call it from a backend, never a browser |

## Step 1: initialize

```http
POST /mcp
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{
  "protocolVersion":"2025-03-26","capabilities":{},
  "clientInfo":{"name":"my-web-backend","version":"1.0"}}}
```
Reply:
```json
{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-03-26",
 "capabilities":{"tools":{"listChanged":false}},
 "serverInfo":{"name":"alien","version":"5.0.0-beta.6"},
 "instructions":"ALIEN is an artificial life simulation ..."}}
```

Then send the notification (no `id`, empty reply body):
```json
{"jsonrpc":"2.0","method":"notifications/initialized"}
```

## Step 2 (optional): list tools

```json
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
```
Returns `result.tools[]`, each with `name`, `description` and `inputSchema` (JSON Schema). The full
reply is saved in [alien-mcp-tools.json](alien-mcp-tools.json).

## Step 3: call a tool

```json
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{
  "name":"get_statistics","arguments":{"max_lineages":5}}}
```
Reply:
```json
{"jsonrpc":"2.0","id":3,"result":{
  "content":[{"type":"text","text":"{\"time_step\":42353972,\"cells\":58696, ...}"}],
  "isError":false}}
```

### Reading `result.content`
- `type: "text"`: most tools put **a JSON document inside the text**. Try `JSON.parse(text)`; if it
  fails, the tool returned prose. `summarize_genomes` and some action tools return prose (see
  doc 3 for how to parse it).
- `type: "image"`: `data` is base64, `mimeType` is `image/jpeg` or `image/png`.
  `take_screenshot` returns one text item (a caption) and one image item.
- Join multiple text items with `\n` before parsing.

### Errors
- **Protocol error**: top-level `error` object (`{"code":-32601,"message":"..."}`), e.g. unknown method.
- **Tool error**: `result.isError: true`, with the message in `content[0].text`, e.g. bad arguments,
  ids not found.
- **Transport**: connection refused = ALIEN not running or MCP disabled. Re-run `initialize` after
  reconnecting.

### Server-sent events
If a reply comes back as `text/event-stream`, the JSON-RPC message is on a line starting with
`data:`. Take the first such line and parse what follows.

## Minimal client: TypeScript (Node 18+)

```ts
const URL = "http://127.0.0.1:8765/mcp";
let session: string | null = null;
let nextId = 1;

async function post(msg: object): Promise<any> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "application/json, text/event-stream",
  };
  if (session) headers["Mcp-Session-Id"] = session;
  const res = await fetch(URL, { method: "POST", headers, body: JSON.stringify(msg),
                                 signal: AbortSignal.timeout(10_000) });
  session = res.headers.get("Mcp-Session-Id") ?? session;
  const body = await res.text();
  if (!body.trim()) return null;
  if ((res.headers.get("Content-Type") ?? "").includes("text/event-stream")) {
    const line = body.split("\n").find(l => l.startsWith("data:"));
    return line ? JSON.parse(line.slice(5)) : null;
  }
  return JSON.parse(body);
}

async function rpc(method: string, params: object) {
  const r = await post({ jsonrpc: "2.0", id: nextId++, method, params });
  if (r?.error) throw new Error(JSON.stringify(r.error));
  return r?.result;
}

export async function connect() {
  session = null;
  await rpc("initialize", { protocolVersion: "2025-03-26", capabilities: {},
                            clientInfo: { name: "web-backend", version: "1.0" } });
  await post({ jsonrpc: "2.0", method: "notifications/initialized" });
}

/** Returns parsed JSON, a string, or { text, image: Buffer } for screenshots. */
export async function call(name: string, args: object = {}) {
  const r = await rpc("tools/call", { name, arguments: args });
  if (r?.isError) throw new Error(r.content?.[0]?.text ?? "tool error");
  const text = r.content.filter((c: any) => c.type === "text").map((c: any) => c.text).join("\n");
  const img = r.content.find((c: any) => c.type === "image");
  if (img) return { text, image: Buffer.from(img.data, "base64"), mime: img.mimeType };
  try { return JSON.parse(text); } catch { return text; }
}
```

## Minimal client: Python (standard library)

This repo's [tools/alien_mcp.py](../../tools/alien_mcp.py) is a complete 69-line version. The core:

```python
import json, urllib.request
URL = "http://127.0.0.1:8765/mcp"

class Alien:
    def __init__(self):
        self.session, self.next_id = None, 1
        self.rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                "clientInfo": {"name": "web-backend", "version": "1.0"}})
        self.post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def post(self, msg):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.session: h["Mcp-Session-Id"] = self.session
        req = urllib.request.Request(URL, json.dumps(msg).encode(), h)
        with urllib.request.urlopen(req, timeout=10) as r:
            self.session = r.headers.get("Mcp-Session-Id") or self.session
            body, ctype = r.read().decode(), r.headers.get("Content-Type", "")
        if not body.strip(): return None
        if "text/event-stream" in ctype:
            body = next(l[5:] for l in body.splitlines() if l.startswith("data:"))
        return json.loads(body)

    def rpc(self, method, params):
        r = self.post({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        self.next_id += 1
        if r and "error" in r: raise RuntimeError(r["error"])
        return r["result"]

    def call(self, name, args=None):
        r = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        if r.get("isError"): raise RuntimeError(r["content"][0]["text"])
        text = "\n".join(c["text"] for c in r["content"] if c["type"] == "text")
        try: return json.loads(text)
        except ValueError: return text
```

## Concurrency

Calls from several threads work, but give each worker **its own client** (its own connection and
id counter) and recreate it after any exception. One slow `summarize_genomes` does not block a
`get_statistics` on another connection.

## Allowlist the tools your backend may call

Hard-code the read tools and refuse anything else, so a bug or a crafted request can never reach a
write tool:

```ts
const READ_TOOLS = new Set([
  "get_statistics", "get_time_info", "get_simulation_info", "list_locations",
  "list_parameter_groups", "get_parameters", "summarize_genomes", "get_genome",
  "find_objects", "inspect_objects", "take_screenshot", "read_documentation",
  "get_json_format", "clear_selection", // clear_selection only to undo find_objects' side effect
]);
```

Note that `find_objects` and `take_screenshot` (with view arguments) are reads with visible side
effects in ALIEN's window; see [05-limits-and-gotchas.md](05-limits-and-gotchas.md).
