#!/usr/bin/env python3
"""M18-W2-01a: read-only tools/list baseline for every :8770 namespace (stdlib only, so before/after use the same client).

  m18_w2_01a_tools_baseline.py --out before.json
  m18_w2_01a_tools_baseline.py --out after.json --compare before.json
The bearer token is read from ~/.config/mcp-gateway/env (PROBE client) and is never printed or written."""
import argparse, http.client, json, os, sys

NAMESPACES = ["knowledge", "web", "web-read", "create", "game", "desktop", "3d_create", "3d_game", "3d_world"]
ENV_FILE = os.path.expanduser("~/.config/mcp-gateway/env")
PORT = int(os.environ.get("MCP_GW_PORT", "8770"))


def token():
    with open(ENV_FILE) as f:
        for line in f:
            if line.startswith("MCP_GW_TOKEN_PROBE="):
                return line.split("=", 1)[1].strip().strip('"')
    sys.exit("MCP_GW_TOKEN_PROBE not found")


def request(path, payload, headers=None, auth=True, timeout=180):
    """One raw HTTP POST. Returns (status, body_text). `headers` may override Host / Origin."""
    h = {"Host": f"127.0.0.1:{PORT}", "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if auth:
        h["Authorization"] = "Bearer " + token()
    h.update(headers or {})
    body = json.dumps(payload).encode()
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=timeout)
    try:
        c.putrequest("POST", path, skip_host=True, skip_accept_encoding=True)
        for k, v in h.items():
            c.putheader(k, v)
        c.putheader("Content-Length", str(len(body)))
        c.endheaders(body)
        r = c.getresponse()
        return r.status, r.read().decode("utf-8", "replace")
    finally:
        c.close()


def rpc(ns, method, params=None):
    status, text = request(f"/mcp/{ns}", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
    if status != 200:
        raise RuntimeError(f"{ns} {method}: HTTP {status} {text[:200]}")
    data = [l[5:].strip() for l in text.splitlines() if l.startswith("data:")]
    msg = json.loads(data[-1] if data else text)
    if "error" in msg:
        raise RuntimeError(f"{ns} {method}: {msg['error']}")
    return msg["result"]


def list_tools(ns):
    tools, cursor = [], None
    while True:
        res = rpc(ns, "tools/list", {"cursor": cursor} if cursor else None)
        tools += res["tools"]
        cursor = res.get("nextCursor")
        if not cursor:
            return tools


def dumps(o):
    return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def snapshot():
    out = {}
    for ns in NAMESPACES:
        tools = sorted(list_tools(ns), key=lambda t: t["name"])
        full = len(dumps(tools))
        schema = sum(len(dumps(t.get("inputSchema", {}))) for t in tools)
        out[ns] = {"count": len(tools), "names": [t["name"] for t in tools], "tools_json_chars": full,
                   "input_schema_chars": schema, "est_tokens": round(full / 4), "tools": tools}
    return out


# What a model actually receives from a tool definition. Everything else (_meta, title, ...) is transport metadata.
def model_view(t):
    return {k: t.get(k) for k in ("name", "description", "inputSchema")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--compare")
    a = ap.parse_args()
    snap = snapshot()
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1, sort_keys=True)
    old = None
    if a.compare:
        with open(a.compare, encoding="utf-8") as f:
            old = json.load(f)
    bad = []
    for ns, v in snap.items():
        line = f"{ns:10s} tools={v['count']:3d} json_chars={v['tools_json_chars']:6d} schema_chars={v['input_schema_chars']:6d} est_tokens={v['est_tokens']:5d}"
        if old:
            o = old[ns]
            same_names = o["names"] == v["names"]
            same_model = [model_view(t) for t in o["tools"]] == [model_view(t) for t in v["tools"]]
            line += f" | names_same={same_names} model_view_same={same_model} raw_same={o['tools'] == v['tools']}"
            if not (same_names and same_model):
                bad.append(ns)
        print(line)
    print("total tools =", sum(v["count"] for v in snap.values()), "| spoke B =",
          sum(snap[n]["count"] for n in ("3d_create", "3d_game", "3d_world")))
    if old:
        print("COMPARE =", "FAIL " + ",".join(bad) if bad else "PASS")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
