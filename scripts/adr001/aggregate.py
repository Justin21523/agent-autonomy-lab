#!/usr/bin/env python3
"""Aggregate :8082 sidecar jsonl per ADR-001 run window (sidecar ts is local UTC+8; run windows are UTC, runs are sequential)."""
import json, glob, datetime, collections, statistics, sys, os, urllib.request
EV = "/mnt/c/ai_projects/agent-autonomy-lab/reports/evidence_w1_02"
LOG = "/mnt/c/ai_tools/ai-llm/sidecar/logs/%s.jsonl"
PFX = sys.argv[1] if len(sys.argv) > 1 else "adr001_run"
out = {}
for n in (1, 2, 3):
    d = f"{EV}/{PFX}{n}"
    t0 = datetime.datetime.strptime(open(d + "/t_start").read().strip(), "%Y-%m-%dT%H:%M:%SZ") + datetime.timedelta(hours=8)
    t1 = datetime.datetime.strptime(open(d + "/t_end").read().strip(), "%Y-%m-%dT%H:%M:%SZ") + datetime.timedelta(hours=8, seconds=2)
    recs = []
    for l in open(LOG % t0.strftime("%Y%m%d")):
        try: r = json.loads(l)
        except Exception: continue
        ts = datetime.datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S")
        if t0 - datetime.timedelta(seconds=1) <= ts <= t1 and str(r.get("client", "")).startswith("pi "): recs.append(r)
    # a record logged in the same second as t_end belongs to the NEXT run: keep only the dominant sid (sid is derived from the run-labelled first prompt)
    dom = collections.Counter(r["session"] for r in recs).most_common(1)[0][0]
    recs = [r for r in recs if r["session"] == dom]
    json.dump(recs, open(d + "/sidecar_records.json", "w"), indent=1)
    turns = [r for r in recs if r.get("n_tools", 0) > 0]
    summ = [r for r in recs if r.get("n_tools", 0) == 0]
    u = lambda r, k: (r.get("usage") or {}).get(k, 0) or 0
    bc = [json.loads(l) for l in open(d + "/bc_events.jsonl")]
    out[n] = dict(
        window_utc=[open(d + "/t_start").read().strip(), open(d + "/t_end").read().strip()],
        wall_s=(t1 - t0).total_seconds() - 2,
        requests_total=len(recs), turns_with_tools=len(turns), summary_requests=len(summ),
        pi_turn_events=max([e.get("turn", 0) for e in bc if e["ev"] == "turn"] or [0]),
        sessions=sorted({r["session"] for r in recs}),
        finish_reason=dict(collections.Counter(r.get("finish_reason") for r in recs)),
        rescue_event=dict(collections.Counter(str(r.get("rescue_event")) for r in recs)),
        status=dict(collections.Counter(r.get("status") for r in recs)),
        prompt_tokens_sum=sum(u(r, "prompt_tokens") for r in recs), completion_tokens_sum=sum(u(r, "completion_tokens") for r in recs),
        peak_prompt_tokens=max([u(r, "prompt_tokens") for r in recs] or [0]),
        ms_per_turn=dict(mean=round(statistics.mean([r["ms"] for r in recs])), median=statistics.median([r["ms"] for r in recs]), max=max(r["ms"] for r in recs)),
        think_budget=[r.get("think_budget") for r in turns],
        gate_blocks=dict(collections.Counter(e.get("gate") for e in bc if e["ev"] == "block")),
        large_write_blocks=sum(1 for e in bc if e.get("gate") == "G1"),
        tests_run=sum(1 for e in bc if e["ev"] == "test_end"), tests_failed=sum(1 for e in bc if e["ev"] == "test_end" and e.get("exit") != 0),
        g2_pass_blocks_prevented=sum(1 for e in bc if e.get("gate") == "G2-pass"),
        executed_same_diff_repeat_tests=(lambda hs: len(hs) - len(set(hs)))([e["hash"] for e in bc if e["ev"] == "test_start"]),
        grader_rc=int(open(d + "/grader_rc").read()), pi_rc=int(open(d + "/pi_rc").read()))
try:
    out["alerts_8083"] = json.load(urllib.request.urlopen("http://127.0.0.1:8083/api/alerts", timeout=5))
except Exception as e: out["alerts_8083"] = f"ERR {e}"
json.dump(out, open(EV + f"/{PFX}aggregate.json", "w"), indent=1, ensure_ascii=False)
print(json.dumps(out, indent=1, ensure_ascii=False))
