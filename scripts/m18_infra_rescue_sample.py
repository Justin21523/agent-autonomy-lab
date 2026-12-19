#!/usr/bin/env python3
"""M18-INFRA-FINAL: one budget=512 request on the loaded engine, full content + reasoning saved (W1-01b only kept 120 chars)."""
import json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m18_budget_probe import PROMPT, count_tokens

body = {"model": "qwen-local", "messages": [{"role": "user", "content": PROMPT}], "max_tokens": 8192, "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": True}, "thinking_budget_tokens": 512}
req = urllib.request.Request("http://127.0.0.1:8082/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
t0 = time.time()
with urllib.request.urlopen(req, timeout=900) as r:
    d = json.load(r)
m = d["choices"][0]["message"]
think = m.get("reasoning_content") or m.get("reasoning") or ""
out = {"ts": time.strftime("%F %T"), "request": body, "wall_s": round(time.time() - t0, 1), "finish": d["choices"][0].get("finish_reason"),
       "usage": d.get("usage"), "reasoning_tokens": count_tokens(think), "reasoning": think, "content": m.get("content") or ""}
json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: out[k] for k in ("wall_s", "finish", "reasoning_tokens", "usage")}), len(think), len(out["content"]))
