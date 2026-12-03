"""Minimal client for ALIEN's MCP server (streamable HTTP), standard library only."""
import json
import urllib.request

URL = "http://127.0.0.1:8765/mcp"


class AlienMCP:
    def __init__(self, url=URL):
        self.url = url
        self.session = None
        self.next_id = 1
        self._rpc("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "comet-driver", "version": "1.0"},
        })
        self._notify("notifications/initialized")

    def _post(self, payload):
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        req = urllib.request.Request(self.url, json.dumps(payload).encode(), headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            sid = resp.headers.get("Mcp-Session-Id")
            if sid:
                self.session = sid
            body = resp.read().decode("utf-8", "replace")
            ctype = resp.headers.get("Content-Type", "")
        if not body.strip():
            return None
        if "text/event-stream" in ctype:
            for line in body.splitlines():
                if line.startswith("data:"):
                    return json.loads(line[5:].strip())
            return None
        return json.loads(body)

    def _notify(self, method, params=None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._post(msg)

    def _rpc(self, method, params):
        msg = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        self.next_id += 1
        resp = self._post(msg)
        if resp and "error" in resp:
            raise RuntimeError(resp["error"])
        return resp.get("result") if resp else None

    def call(self, tool, args=None):
        result = self._rpc("tools/call", {"name": tool, "arguments": args or {}})
        if result and result.get("isError"):
            raise RuntimeError(result)
        texts = [c.get("text", "") for c in (result or {}).get("content", []) if c.get("type") == "text"]
        joined = "\n".join(texts)
        try:
            return json.loads(joined)
        except ValueError:
            return joined


if __name__ == "__main__":
    a = AlienMCP()
    print(json.dumps(a.call("list_locations"), indent=1)[:600])
