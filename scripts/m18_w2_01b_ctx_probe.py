#!/usr/bin/env python3
"""M18-W2-01b: idle tools/list size and one search_tools peak per namespace (est_tokens = chars/4, W2-01a method),
cross-checked with the real prompt_tokens of :8082 and of the engine port :8080 (minus a bare "hi"). Read-only."""
import json, os, sys, urllib.request
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import m18_w2_01a_tools_baseline as gw

QUERIES = {"3d_factory": "search published 3D assets", "3d_create": "diagnose a 3D asset rig and motion",
           "web": "take a screenshot of the page", "web-read": "open a page and read the accessibility snapshot",
           "desktop": "screenshot the desktop windows"}
EXTRA = ["generate a 3D theme kit batch", "export STL for 3D printing", "validate spatial layout physics world terrain",
         "click type fill form", "search"]


def post(body, port):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["usage"]["prompt_tokens"]


def prompt_tokens(tools, port=8082):
    body = {"model": "llm-local/iq3s", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1, "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False}}
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                                          "parameters": t["inputSchema"]}} for t in tools]
    return post(body, port)


def main():
    base, base8080 = prompt_tokens([]), prompt_tokens([], 8080)
    out = {}
    for ns, q in QUERIES.items():
        tools = gw.list_tools(ns)
        idle = round(len(gw.dumps(tools)) / 4)
        sizes = {}
        for query in [q, *EXTRA]:
            res = gw.rpc(ns, "tools/call", {"name": "search_tools", "arguments": {"query": query}})
            sizes[query] = res["content"][0]["text"]
        worst = max(sizes, key=lambda k: len(sizes[k]))
        peak = idle + round(len(sizes[worst]) / 4)
        fn = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                             "parameters": t["inputSchema"]}} for t in tools]
        hist = {"model": "llm-local/iq3s", "max_tokens": 1, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False},
                "tools": fn, "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "search_tools", "arguments": json.dumps({"query": worst})}}]},
                    {"role": "tool", "tool_call_id": "c1", "content": sizes[worst]}]}
        out[ns] = {"idle_est": idle, "peak_est": peak, "worst_query": worst}
        for port, b in ((8082, base), (8080, base8080)):
            out[ns][f"idle_{port}"] = prompt_tokens(tools, port) - b
            out[ns][f"peak_{port}"] = post(hist, port) - b
        print(ns, out[ns])
    print(json.dumps(out))
    return 0 if all(out[n]["idle_est"] <= 1100 and out[n]["idle_8082"] <= 1100 for n in ("3d_factory", "web")) and \
        all(v["peak_est"] <= 2500 and v["peak_8082"] <= 2500 for v in out.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
