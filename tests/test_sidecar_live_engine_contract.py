#!/usr/bin/env python3
"""LIVE engine contract for the :8082 sidecar -- real engines, no mocks.  MUST be run after any sidecar change.

    python3 tests/test_sidecar_live_engine_contract.py                    # whatever engine is active now
    python3 tests/test_sidecar_live_engine_contract.py --engine all       # iq3s -> fast -> back to iq3s
    python3 tests/test_sidecar_live_engine_contract.py --engine fast      # engine-switch fast, test, switch back to iq3s
    python3 tests/test_sidecar_live_engine_contract.py --engine q6        # needs h3-studio stopped first (engine-switch refuses otherwise)
    SIDECAR_LIVE=1 python3 -m pytest tests/test_sidecar_live_engine_contract.py     # current engine, via pytest (skipped without SIDECAR_LIVE)

--url / --log-dir point at a shadow instance.  Engine switching goes through `engine-switch`, which refuses while ComfyUI / gpu-lease are busy.
Contract: every case -> HTTP 200 with non-empty content (or a valid tool call), and no 400 from the engine in the sidecar's log.
On fast and q6 additionally: budget=512 must hold reasoning to <= 512 (+10%) and clearly below the unbudgeted control.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from m18_budget_probe import PROMPT as SEATS, count_tokens  # noqa: E402  (same five-seat puzzle as M18-ENGINE-CHECK)

SIDECAR_LOGS = "/mnt/c/ai_tools/ai-llm/sidecar/logs"
EASY = "What is 17 * 23? Reply with the number and one short sentence."
TOOL = [{"type": "function", "function": {"name": "record_answer", "description": "Record the final numeric answer.",
                                          "parameters": {"type": "object", "properties": {"value": {"type": "integer"}}, "required": ["value"]}}}]


def active_engine():
    out = subprocess.run(["ai-llm", "status"], capture_output=True, text=True, timeout=60).stdout
    for ln in out.splitlines():
        if ln.startswith("active profile: "):
            return ln.split()[2]
    return None


def switch(engine):
    if active_engine() == engine:
        return
    q = json.load(urllib.request.urlopen("http://127.0.0.1:8188/queue", timeout=10))
    if q.get("queue_running") or q.get("queue_pending"):
        raise RuntimeError("ComfyUI queue is not empty: refusing to switch engines")
    r = subprocess.run(["engine-switch", engine], capture_output=True, text=True, timeout=1500)
    print(r.stdout[-1500:], r.stderr[-800:], flush=True)
    if r.returncode or active_engine() != engine:
        raise RuntimeError(f"engine-switch {engine} failed (rc={r.returncode})")
    time.sleep(6)                                    # the sidecar caches the detected engine for 5 s


def chat(url, body, timeout=900):
    """-> dict(status, content, reasoning, tool_calls, finish, wall_s[, error])"""
    req = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "User-Agent": "sidecar-live-contract/1.0"}, method="POST")
    out = {"status": None, "content": "", "reasoning": "", "tool_calls": [], "finish": None}
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out["status"] = r.status
            if "event-stream" in r.headers.get("content-type", ""):
                for line in r.read().decode("utf-8", "replace").split("\n"):
                    if not line.startswith("data:") or "[DONE]" in line:
                        continue
                    for ch in json.loads(line[5:]).get("choices") or []:
                        d = ch.get("delta") or {}
                        out["content"] += d.get("content") or ""
                        out["reasoning"] += d.get("reasoning_content") or ""
                        out["tool_calls"] += d.get("tool_calls") or []
                        out["finish"] = ch.get("finish_reason") or out["finish"]
            else:
                ch = json.load(r)["choices"][0]
                m = ch["message"]
                out.update(content=m.get("content") or "", reasoning=m.get("reasoning_content") or m.get("reasoning") or "",
                           tool_calls=m.get("tool_calls") or [], finish=ch.get("finish_reason"))
    except urllib.error.HTTPError as e:
        out["status"] = e.code
        out["error"] = e.read().decode("utf-8", "replace")[:300]
    except Exception as e:
        out["error"] = repr(e)[:300]
    out["wall_s"] = round(time.time() - t0, 1)
    return out


def valid_call(tc):
    try:
        return bool(tc["function"]["name"]) and isinstance(json.loads(tc["function"]["arguments"]), dict)
    except Exception:
        return False


def log_rows(log_dir, since):
    rows = []
    try:
        with open(os.path.join(log_dir, time.strftime("%Y%m%d") + ".jsonl")) as f:
            for ln in f:
                r = json.loads(ln)
                if r.get("ts", "") >= since and "ms" in r:
                    rows.append(r)
    except OSError:
        pass
    return rows


def vllm_metrics():
    out = {}
    try:
        for ln in urllib.request.urlopen("http://127.0.0.1:8080/metrics", timeout=10).read().decode().splitlines():
            if ln.startswith("vllm:num_requests_running{"):
                out["running"] = out.get("running", 0) + float(ln.rsplit(" ", 1)[1])
            elif ln.startswith("vllm:request_success_total{") and 'finished_reason="abort"' in ln:
                out["aborted"] = out.get("aborted", 0) + float(ln.rsplit(" ", 1)[1])
    except Exception as e:
        out["error"] = repr(e)[:200]
    return out


def cases(engine):
    def b(content, model=f"llm-local/{engine}", **kw):
        return dict({"model": model, "messages": [{"role": "user", "content": content}], "max_tokens": 8192, "temperature": 0}, **kw)
    out = [("effort_none", b(EASY, reasoning_effort="none")),
           ("enable_thinking_false", b(EASY, enable_thinking=False)),
           ("effort_low", b(SEATS, reasoning_effort="low")),
           ("effort_low_stream", b(SEATS, reasoning_effort="low", stream=True)),
           ("effort_medium", b(SEATS, reasoning_effort="medium")),
           ("profile_default", b(SEATS)),
           ("budget_512_profile", b(SEATS, thinking_budget_tokens=512)),
           ("tool_call_low", b("Compute 17 * 23, then report it by calling record_answer.", reasoning_effort="low", tools=TOOL))]
    return out


def run_engine(engine, url, log_dir):
    since = time.strftime("%F %T")
    before = vllm_metrics() if engine == "fast" else None
    results, failures = [], []

    def one(name, body):
        r = chat(url, body)
        ok = r["status"] == 200 and bool(r["content"].strip() or any(valid_call(t) for t in r["tool_calls"]))
        row = {"case": name, "status": r["status"], "ok": ok, "content_chars": len(r["content"]), "reasoning_chars": len(r["reasoning"]),
               "tool_calls": len(r["tool_calls"]), "finish": r["finish"], "wall_s": r["wall_s"], "content_head": r["content"][:120]}
        if "error" in r:
            row["error"] = r["error"]
        results.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if not ok:
            failures.append(name)
        return r, row

    for name, body in cases(engine):
        one(name, body)

    compare = None
    if engine in ("fast", "q6"):
        base = {"model": "qwen-local", "messages": [{"role": "user", "content": SEATS}], "max_tokens": 8192, "temperature": 0,
                "chat_template_kwargs": {"enable_thinking": True}}
        compare = {}
        for name, extra in (("control_no_budget", {}), ("budget_512", {"thinking_budget_tokens": 512}),
                            ("budget_512_stream", {"thinking_budget_tokens": 512, "stream": True})):
            r, row = one(name, dict(base, **extra))
            row["reasoning_tokens"] = count_tokens(r["reasoning"])
            compare[name] = {k: row[k] for k in ("reasoning_tokens", "reasoning_chars", "content_chars", "status", "wall_s")}
        c = compare["control_no_budget"]["reasoning_tokens"]
        for name in ("budget_512", "budget_512_stream"):
            t = compare[name]["reasoning_tokens"]
            compare[name]["le_budget"] = bool(t) and t <= 512 * 1.1
            compare[name]["clearly_shorter"] = bool(t and c) and t < 0.6 * c
            if not (compare[name]["le_budget"] and compare[name]["clearly_shorter"]):
                failures.append(name + "_budget")
        print("compare:", json.dumps(compare), flush=True)

    rows = log_rows(log_dir, since)
    bad = [r for r in rows if r.get("status") != 200 or r.get("upstream_err")]
    if not rows:
        failures.append("no_sidecar_log_rows")
    if bad:
        failures.append("engine_errors_in_sidecar_log")
    summary = {"engine": engine, "ts": since, "url": url, "cases": results, "compare": compare,
               "log": {"requests": len(rows), "non_200_or_upstream_err": len(bad), "http_400": sum(r.get("status") == 400 for r in rows),
                       "rescue_events": [r["rescue_event"] for r in rows if r.get("rescue_event")],
                       "think_cap": [r["think_cap"] for r in rows if r.get("think_cap")]},
               "failures": failures, "PASS": not failures}
    if before is not None:
        time.sleep(3)
        summary["vllm_metrics"] = {"before": before, "after": vllm_metrics()}
        if summary["vllm_metrics"]["after"].get("running", 0) > 0:
            summary["failures"].append("vllm_request_still_running_after_cut")
            summary["PASS"] = False
    print("log:", json.dumps(summary["log"]), flush=True)
    print(f"[{engine}] {'PASS' if summary['PASS'] else 'FAIL ' + str(failures)}", flush=True)
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="current", choices=["current", "iq3s", "fast", "q6", "all"])
    ap.add_argument("--url", default="http://127.0.0.1:8082")
    ap.add_argument("--log-dir", default=SIDECAR_LOGS)
    ap.add_argument("--out", help="write the JSON results here")
    a = ap.parse_args(argv)
    plan = ["iq3s", "fast"] if a.engine == "all" else [active_engine() if a.engine == "current" else a.engine]
    results = []
    switched = False
    try:
        for eng in plan:
            if eng != active_engine():
                switched = True
                switch(eng)
            results.append(run_engine(eng, a.url, a.log_dir))
    finally:
        if switched:
            switch("iq3s")
            print("restored engine:", active_engine(), flush=True)
    if a.out:
        with open(a.out, "w") as f:
            json.dump(results, f, indent=1, ensure_ascii=False)
    return 0 if results and all(r["PASS"] for r in results) else 1


def test_live_contract_current_engine():
    import pytest
    if not os.environ.get("SIDECAR_LIVE"):
        pytest.skip("live engine test: set SIDECAR_LIVE=1 (talks to the real :8082 and the loaded model)")
    assert main([]) == 0


if __name__ == "__main__":
    sys.exit(main())
