#!/usr/bin/env python3
"""M18-ENGINE-TUNE: fixed code/agent and prose question sets. Per prompt: 1 warm-up (discarded) + n=3, median.

temperature=0, enable_thinking=false, max_tokens=2048, every measured run must produce >= 1024 completion tokens.
Decode tok/s source (--mode):
  vllm   : engine /metrics deltas, (completion_tokens-1)/request_decode_time_seconds (independent of tool-call parser
           buffering); spec acceptance = accepted/drafted token counters.  Runs that overlap foreign requests are flagged.
  server : response `timings.predicted_per_second` (llama.cpp / Strata); acceptance from timings.draft_n[_accepted].

usage: m18_engine_tune_probe.py <out.json> --mode vllm|server [--groups code,prose] [--port 8080] [--engine-port 8081]
"""
import argparse, json, os, re, statistics, sys, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.join(HERE, "..", "benchmarks", "engine_tune")
sys.path.insert(0, HERE)
import d8b_sdecode_probe as d8b  # noqa: E402

MAX_TOKENS = 2048
TOOLS = [{"type": "function", "function": {"name": "write_file", "description": "Create or overwrite a file.",
          "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                         "required": ["path", "content"]}}}]
AGENT_SYS = ("You are a coding agent working in an empty git repository. Do not explore first. "
             "Complete the task by calling write_file with the full file contents.")


def groups():
    adr = open(os.path.join(HERE, "adr001", "task_prompt.txt")).read().replace("[RUN_LABEL]", "").strip()
    target = open(os.path.join(BENCH, "fixture_edit_target.py")).read()
    return {
        "code": {
            # real W1-02 ADR run task, issued as an agent turn with tools
            "adr_toolcall": {"messages": [{"role": "system", "content": AGENT_SYS}, {"role": "user", "content": adr}], "tools": TOOLS},
            "py_module": {"messages": [{"role": "user", "content":
                "Write a complete Python module implementing a persistent job scheduler: a priority queue with delayed jobs, "
                "retries with exponential backoff, a SQLite store, a worker pool using threads, graceful shutdown, a CLI with "
                "argparse, and a unittest suite covering all of it. Output only the code, with docstrings."}]},
            "file_edit": {"messages": [{"role": "user", "content":
                "Here is a Python file:\n\n```python\n" + target + "```\n\nRewrite the whole file adding type hints to every "
                "function and a docstring to every function and class. Keep behaviour identical. Output the complete file."}]},
        },
        "prose": {
            "manual_en": {"messages": [{"role": "user", "content": d8b.PROMPT}]},
            "essay_zh": {"messages": [{"role": "user", "content":
                "請用繁體中文寫一篇至少兩千字的長篇散文，主題是「家裡的工作室與一年四季」，描寫不同季節裡在工作室做事的感受、聲音、光線與回憶。"
                "全文用完整段落敘述，不要條列，不要提早結束。"}]},
        },
    }


def metrics(port):
    txt = urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=10).read().decode()
    want = {"drafted": "vllm:spec_decode_num_draft_tokens_total", "accepted": "vllm:spec_decode_num_accepted_tokens_total",
            "decode_s": "vllm:request_decode_time_seconds_sum", "success": "vllm:request_success_total",
            "gen": "vllm:generation_tokens_total"}
    out = dict.fromkeys(want, 0.0)
    for line in txt.splitlines():
        for k, name in want.items():
            if line.startswith(name + "{"):
                out[k] += float(line.rsplit(" ", 1)[1])
    return out


def post(port, spec):
    body = {"model": "qwen-local", "max_tokens": MAX_TOKENS, "temperature": 0, "stream": False,
            "chat_template_kwargs": {"enable_thinking": False}, "enable_thinking": False, **spec}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=1800) as r:
            return r.status, json.loads(r.read()), time.time() - t0
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read()[:300].decode("replace")}, time.time() - t0


def one(a, spec):
    before = metrics(a.engine_port) if a.mode == "vllm" else None
    status, d, wall = post(a.port, spec)
    u = d.get("usage") or {}
    ch = (d.get("choices") or [{}])[0]
    r = {"http": status, "wall_s": round(wall, 2), "prompt_tokens": u.get("prompt_tokens"),
         "completion_tokens": u.get("completion_tokens"), "finish_reason": ch.get("finish_reason"),
         "tool_calls": len((ch.get("message") or {}).get("tool_calls") or []), "tok_s": None, "accept": None}
    if status != 200:
        r["error"] = d.get("error")
        return r
    if a.mode == "vllm":
        time.sleep(1.0)
        after = metrics(a.engine_port)
        delta = {k: after[k] - before[k] for k in after}
        if delta["decode_s"] > 0:
            r["tok_s"] = round((r["completion_tokens"] - 1) / delta["decode_s"], 2)
        if delta["drafted"] > 0:
            r["accept"] = round(delta["accepted"] / delta["drafted"], 4)
        r["drafted"], r["accepted"] = int(delta["drafted"]), int(delta["accepted"])
        r["contaminated"] = delta["success"] != 1
    else:
        t = d.get("timings") or {}
        r["tok_s"] = t.get("predicted_per_second")
        if t.get("draft_n"):
            r["drafted"], r["accepted"] = t["draft_n"], t.get("draft_n_accepted")
            r["accept"] = round(r["accepted"] / r["drafted"], 4)
    return r


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 4) if xs else None


def cg_events(path):
    if not path:
        return None
    try:
        d = dict(l.split() for l in open(path + "/memory.events"))
        return {"high": int(d["high"]), "max": int(d["max"]), "oom_kill": int(d["oom_kill"]),
                "current_gib": round(int(open(path + "/memory.current").read()) / 2**30, 2)}
    except OSError:
        return None


def long_run(a, res):
    """S-Decode (fixed d8b prompt, 1536 tok) and long-context points (fresh salt per request): 1 warm-up + n=3 each."""
    import uuid
    import d8b_highctx_probe as hc
    res["cases"] = {}
    res["events_start"] = cg_events(a.cgroup)
    for name, n in [("sdecode", 0)] + [(f"ctx{x}", int(x)) for x in a.long.split(",")]:
        def req():
            if not n:
                return d8b.short_probe(a.port)
            msg = hc.build(int(n / 1.105), uuid.uuid4().hex[:8])   # filler is ~1.105x nominal (measured in D8b)
            return d8b.chat([{"role": "user", "content": msg}], 1024, a.port, timeout=3600)
        before = cg_events(a.cgroup)
        warm = req(); runs = [req() for _ in range(a.runs)]
        c = res["cases"][name] = {"warmup": warm, "runs": runs, "median_tok_s": med([r.get("predicted_per_second") for r in runs]),
                                  "events_before": before, "events_after": cg_events(a.cgroup)}
        c["valid"] = all(r.get("http") == 200 and (r.get("completion_tokens") or 0) >= 1024 for r in runs)
        print(name, [r.get("predicted_per_second") for r in runs], "median", c["median_tok_s"], "ptok",
              runs[0].get("prompt_tokens"), "valid", c["valid"], "events", c["events_after"], flush=True)
        json.dump(res, open(a.out, "w"), indent=1)
    res["events_end"] = cg_events(a.cgroup)
    json.dump(res, open(a.out, "w"), indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out"); ap.add_argument("--mode", choices=["vllm", "server"], required=True)
    ap.add_argument("--long", default="", help="server mode: sdecode + long-context sizes, e.g. 65536,131072,200000")
    ap.add_argument("--cgroup", default="", help="cgroup dir whose memory.events high count is recorded")
    ap.add_argument("--groups", default="code,prose"); ap.add_argument("--only", default="", help="comma list of prompt names"); ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--port", type=int, default=8080); ap.add_argument("--engine-port", type=int, default=8081)
    a = ap.parse_args()
    res = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "mode": a.mode, "max_tokens": MAX_TOKENS, "runs_per_prompt": a.runs, "groups": {}}
    if a.long:
        return long_run(a, res)
    for g in a.groups.split(","):
        out = res["groups"][g] = {"prompts": {}}
        for name, spec in groups()[g].items():
            if a.only and name not in a.only.split(","):
                continue
            warm = one(a, spec)
            runs = [one(a, spec) for _ in range(a.runs)]
            p = out["prompts"][name] = {"warmup": warm, "runs": runs, "median_tok_s": med([r["tok_s"] for r in runs]),
                                        "median_accept": med([r["accept"] for r in runs])}
            p["valid"] = all(r["http"] == 200 and (r["completion_tokens"] or 0) >= 1024 and r["tok_s"]
                             and not r.get("contaminated") for r in runs)
            print(g, name, "tok/s", [r["tok_s"] for r in runs], "median", p["median_tok_s"], "accept", p["median_accept"],
                  "ctok", [r["completion_tokens"] for r in runs], "tools", runs[0]["tool_calls"], "valid", p["valid"], flush=True)
            json.dump(res, open(a.out, "w"), indent=1)
        out["median_tok_s"] = med([p["median_tok_s"] for p in out["prompts"].values()])
        out["mean_tok_s"] = round(statistics.mean(p["median_tok_s"] for p in out["prompts"].values()), 2)
        out["median_accept"] = med([p["median_accept"] for p in out["prompts"].values()])
        print("GROUP", g, "median", out["median_tok_s"], "mean", out["mean_tok_s"], "accept", out["median_accept"], flush=True)
    json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
