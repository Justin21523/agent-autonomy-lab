#!/usr/bin/env python3
"""M18-ENGINE-CHECK: Sidecar (:8082) thinking-budget key live check (closes W1-00 ledger item).

Two identical complex-reasoning requests, thinking ON, temperature 0, model=qwen-local (so the sidecar injects no profile default):
  control = no budget key           test = thinking_budget_tokens=<budget>  (sidecar translates per backend:
                                                       vllm -> thinking_token_budget, llama.cpp -> thinking_budget_tokens)
Pass: test reasoning tokens <= budget (+10% slack), content non-empty, test reasoning clearly shorter than control.
Reasoning tokens = usage.completion_tokens_details.reasoning_tokens when the engine reports it, else /tokenize of the
reasoning text on the engine port (:8080, after the sidecar normalised the response).

usage: m18_budget_probe.py <engine-label> <out.json> [--budget 512] [--max-tokens 8192]
"""
import argparse, json, time, urllib.request

PROMPT = ("Solve carefully and show a short final answer. Five colleagues (Ann, Ben, Cara, Dev, Eli) sit in a row of five chairs. "
          "Ann is not at either end. Ben sits somewhere to the left of Cara, not adjacent. Dev sits directly next to Eli. "
          "Cara is not in the middle chair. Eli is not next to Ann. Ben is not in chair 1. "
          "List every valid seating order (left to right), verify each one against every rule, and state how many there are.")


def post(url, body, timeout=1800):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def count_tokens(text, port=8080):
    if not text:
        return 0
    for body in ({"content": text}, {"model": "qwen-local", "prompt": text}):
        try:
            d = post(f"http://127.0.0.1:{port}/tokenize", body, 60)
            if isinstance(d.get("tokens"), list):
                return len(d["tokens"])
            if "count" in d:
                return d["count"]
        except Exception:
            continue
    return None


def run(label, extra, max_tokens):
    body = {"model": "qwen-local", "messages": [{"role": "user", "content": PROMPT}], "max_tokens": max_tokens,
            "temperature": 0, "stream": False, "chat_template_kwargs": {"enable_thinking": True}}
    body.update(extra)
    t0 = time.time()
    try:
        d = post("http://127.0.0.1:8082/v1/chat/completions", body)
    except Exception as e:
        return {"label": label, "error": repr(e)[:400], "extra": extra}
    m = d["choices"][0]["message"]; u = d.get("usage", {})
    rt = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    rtxt = m.get("reasoning_content") or m.get("reasoning") or ""
    meas = "usage" if rt else "tokenize"
    if not rt:
        rt = count_tokens(rtxt)
    return {"label": label, "request_extra": extra, "wall_s": round(time.time() - t0, 1), "completion_tokens": u.get("completion_tokens"),
            "reasoning_tokens": rt, "reasoning_measured_by": meas, "reasoning_chars": len(rtxt),
            "content_chars": len(m.get("content") or ""), "content_nonempty": bool((m.get("content") or "").strip()),
            "content_head": (m.get("content") or "")[:160], "finish_reason": d["choices"][0].get("finish_reason")}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("engine"); ap.add_argument("out")
    ap.add_argument("--budget", type=int, default=512); ap.add_argument("--max-tokens", type=int, default=8192)
    a = ap.parse_args()
    res = {"engine": a.engine, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "budget": a.budget, "max_tokens": a.max_tokens}
    res["control"] = run("control_no_budget", {}, a.max_tokens); print(json.dumps(res["control"]), flush=True)
    res["test"] = run(f"test_budget_{a.budget}", {"thinking_budget_tokens": a.budget}, a.max_tokens); print(json.dumps(res["test"]), flush=True)
    c, t = res["control"], res["test"]
    try:
        ok_le = t["reasoning_tokens"] <= a.budget * 1.1
        ok_content = t["content_nonempty"]
        ok_shorter = t["reasoning_tokens"] < 0.6 * c["reasoning_tokens"]
        res["verdict"] = {"reasoning_le_budget": ok_le, "content_nonempty": ok_content, "clearly_shorter_than_control": ok_shorter,
                          "PASS": bool(ok_le and ok_content and ok_shorter)}
    except Exception as e:
        res["verdict"] = {"PASS": False, "error": repr(e)}
    print(json.dumps(res["verdict"]))
    json.dump(res, open(a.out, "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
