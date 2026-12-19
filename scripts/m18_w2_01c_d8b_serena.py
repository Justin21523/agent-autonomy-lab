#!/usr/bin/env python3
"""M18-W2-01c: d8b_stress_30m.py (H3 + iq3s + Blender) while Serena stays loaded in ai.slice/ai-coding.slice, then wait for
its idle exit.  m18_w2_01c_d8b_serena.py <outdir> [--minutes 10] [--warmup] [--no-serena]
--warmup repeats the D8b-5 start procedure (long-context iq3s requests); --no-serena is the control run."""
import glob, json, os, statistics, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.dont_write_bytecode = True
import test_w2_01c_oss_mcp as t  # noqa: E402  (gateway client helpers)

GRAPH = f"{ROOT}/reports/evidence_d8a_verify/h3/h3_c78_reference_graph.json"
BLEND = "/mnt/c/ai_projects/3d-factory/artifacts/staging/forge_ember_ash_tree_1dc47d8c/generated_raw.glb"
AI = os.path.dirname(t.SLICE_CG)


def kv(path):
    try:
        return {l.split()[0]: int(l.split()[1]) for l in open(path).read().splitlines()}
    except OSError:
        return {}


def num(path):
    try:
        return int(open(path).read())
    except (OSError, ValueError):
        return 0


def sample():
    return {"ts": time.strftime("%H:%M:%S"), "scopes": len(t.scopes("serena")),
            "lsp": len(t.gateway_pids("serena/lsp/node_modules")),
            "coding_bytes": num(f"{t.SLICE_CG}/memory.current"), "coding_events": kv(f"{t.SLICE_CG}/memory.events"),
            "ai_bytes": num(f"{AI}/memory.current"), "ai_events": kv(f"{AI}/memory.events")}


def serena():
    err, text = t.via("serena", "find_symbol", {"name_path_pattern": "jl", "relative_path": "scripts/d8b_stress_30m.py"})
    return not err and '"Function"' in text


def warmup(out):
    import d8b_sdecode_probe as probe
    with open(f"{out}/warmup.jsonl", "w") as f:
        for n in (32768, 49152, 40960, 65536, 49152, 0):
            r = probe.long_context_request(n, salt=f"w{time.time_ns()}") if n else probe.short_probe()
            f.write(json.dumps({"ctx": n, **r}) + "\n"); f.flush()


def main():
    out = sys.argv[1]; minutes = sys.argv[sys.argv.index("--minutes") + 1] if "--minutes" in sys.argv else "10"
    use = "--no-serena" not in sys.argv
    os.makedirs(out, exist_ok=True)
    if "--warmup" in sys.argv:
        warmup(out)
    if use:
        assert serena(), "serena did not answer before the run"
    first = sample(); assert bool(first["lsp"]) == use, "unexpected language server state"
    since = time.strftime("%Y-%m-%d %H:%M:%S")
    samples, calls = [first], []
    with open(f"{out}/stress_console.log", "w") as log:
        p = subprocess.Popen([sys.executable, f"{HERE}/d8b_stress_30m.py", GRAPH, f"{out}/stress", "--minutes", minutes,
                              "--blender-input", BLEND], stdout=log, stderr=subprocess.STDOUT)
        while p.poll() is None:
            try:
                if use:
                    calls.append(serena())
            except Exception as e:
                calls.append(False); print("serena call failed:", repr(e)[:200], flush=True)
            samples.append(sample()); time.sleep(30)
    last_call = time.time()
    while time.time() - last_call < 300 and t.scopes("serena"):
        time.sleep(5)
    after = sample()
    probes = [json.loads(l) for l in open(f"{out}/stress/iq3s_runs.jsonl")]
    h3 = [json.loads(l) for l in open(f"{out}/stress/h3_runs.jsonl")]
    j = subprocess.run(f"journalctl --since '{since}' --no-pager -o cat | grep -E 'NVRM: Xid|oom-kill|Out of memory|systemd-oomd.*[Kk]ill'",
                       shell=True, capture_output=True, text=True).stdout.splitlines()
    summary = {"stress_rc": p.returncode, "minutes": minutes, "serena_calls": len(calls), "serena_ok": sum(calls),
               "with_serena": use, "lsp_loaded_all_samples": all(s["lsp"] for s in samples),
               "coding_peak_bytes": max(s["coding_bytes"] for s in samples), "ai_peak_bytes": max(s["ai_bytes"] for s in samples),
               "ai_events_start": first["ai_events"], "ai_events_end": after["ai_events"],
               "coding_events_peak_oom_kill": max(s["coding_events"].get("oom_kill", 0) for s in samples),
               "probes": probes, "h3_status": [r["status"] for r in h3], "h3_exec_s": [r.get("exec_s") for r in h3],
               "journal_hits": j, "idle_exit_s": round(time.time() - last_call, 1), "after": after,
               "blender_job_log": open(f"{out}/stress/blender_job.log.jsonl").read()[-600:] if os.path.exists(f"{out}/stress/blender_job.log.jsonl") else None}
    summary["short_probe_median"] = statistics.median([r["predicted_per_second"] for r in probes if r["kind"] == "short"])
    json.dump(samples, open(f"{out}/serena_samples.json", "w"))
    json.dump(summary, open(f"{out}/summary.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in summary.items() if k not in ("probes",)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
