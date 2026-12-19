#!/usr/bin/env python3
"""M18-W2-02a, read-only diagnosis of the W2-01b "2x tokens via :8082" observation (no code of :8082 is changed).
A shadow copy of the sidecar (random-free ports 18082/18083, logs in a temp dir) forwards to a local capture proxy that
records each request body and relays it to the engine :8080. For the same post-search request the script reports
(a) what the sidecar changed on the wire and (b) prompt_tokens for both ports in both call orders."""
import http.server, json, os, subprocess, sys, tempfile, threading, time, urllib.request
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import m18_w2_01a_tools_baseline as gw

SIDECAR = "/mnt/c/ai_tools/ai-llm/sidecar/sidecar.py"
CAPTURED = []


class Capture(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _relay(self, body=None):
        req = urllib.request.Request("http://127.0.0.1:8080" + self.path, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            out, ctype = r.read(), r.headers.get("Content-Type", "application/json")
        self.send_response(200); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(out)))
        self.send_header("Connection", "close"); self.end_headers(); self.wfile.write(out)

    def do_GET(self): self._relay()

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        CAPTURED.append(json.loads(body))
        self._relay(body)


def post(body, port):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.load(r)
    u = d["usage"]
    return {"prompt_tokens": u["prompt_tokens"], "details": u.get("prompt_tokens_details"), "timings": d.get("timings")}


def diff(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for k in sorted(set(a) | set(b)) for x in diff(a.get(k, "<absent>"), b.get(k, "<absent>"), f"{path}.{k}")]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [x for i, (x1, x2) in enumerate(zip(a, b)) for x in diff(x1, x2, f"{path}[{i}]")]
    return [] if a == b else [{"path": path, "client": str(a)[:120], "engine": str(b)[:120]}]


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Capture)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    tmp = tempfile.mkdtemp()
    side = subprocess.Popen([sys.executable, "-B", SIDECAR, "--listen-port", "18082", "--upstream-port", str(srv.server_address[1]),
                             "--trace-port", "18083", "--log-dir", tmp, "--trace-dir", tmp], stdout=subprocess.DEVNULL)
    out = {}
    try:
        time.sleep(2)
        for n, (ns, query) in enumerate((("web-read", "export STL for 3D printing"), ("web", "export STL for 3D printing"))):
            tools = gw.list_tools(ns)
            result = gw.rpc(ns, "tools/call", {"name": "search_tools", "arguments": {"query": query}})["content"][0]["text"]
            fn = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                                    "parameters": t["inputSchema"]}} for t in tools]

            def body(tag):   # tag makes the first system token unique, so no prompt-cache carry-over between measurements
                return {"model": "llm-local/iq3s", "max_tokens": 1, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False},
                        "tools": fn, "messages": [{"role": "user", "content": tag + " hi"},
                        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
                            "name": "search_tools", "arguments": json.dumps({"query": query})}}]},
                        {"role": "tool", "tool_call_id": "c1", "content": result}]}
            CAPTURED.clear()
            client_usage = post(body("x"), 18082)
            sent, wires = body("x"), list(CAPTURED)
            r = out[ns] = {"result_chars": len(result), "upstream_requests_for_one_client_request": len(wires),
                           "usage_reported_to_client": client_usage["prompt_tokens"],
                           "wire": [{"diff": [d for d in diff(sent, w) if d["path"] != ".messages"],
                                     "n_messages": len(w["messages"]), "roles": [m["role"] for m in w["messages"]],
                                     "appended": [str(m.get("content"))[:200] for m in w["messages"][len(sent["messages"]):]],
                                     "first_messages_unchanged": w["messages"][:len(sent["messages"])] == sent["messages"]} for w in wires]}
            r["each_wire_body_to_8080"] = [post({k: v for k, v in w.items() if k not in ("stream", "stream_options")}, 8080)["prompt_tokens"]
                                           for w in wires]
            r["with_max_tokens_32_via_8082"] = None
            CAPTURED.clear()
            u = post(dict(body("y"), max_tokens=64), 18082)
            r["with_max_tokens_64_via_8082"] = {"upstream_requests": len(CAPTURED), "prompt_tokens": u["prompt_tokens"]}
            del r["with_max_tokens_32_via_8082"]
            stamp = int(time.time()) % 100000
            r["original_to_8080"] = post(body(f"r{stamp}a{n}"), 8080)["prompt_tokens"]
    finally:
        side.terminate(); side.wait(timeout=10); srv.shutdown()
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
