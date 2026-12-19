#!/usr/bin/env python3
"""M18-ENGINE-CHECK step 3: restricted Strata sweep (<= 10 configs) on iq3s with three prompt types.

Stage A: --pool-workers 15 (current) x --spec {4(baseline),2,3,6}.  Stage B: best-spec x --pool-workers {8,12}.
Each config: write strata_iq3s.json (only --spec / --pool-workers changed), restart ai-llm-iq3s.service, wait for
/v1/models + /health, 2 discarded warm-up requests, then 3 prompts (code / Traditional-Chinese prose / JSON) x n=3
(temperature=0, enable_thinking=false, max_tokens=1024, server timings.predicted_per_second).
The original strata_iq3s.json is ALWAYS restored (and byte-compared with the backup) in a finally block.

usage: m18_strata_sweep.py <outdir> [--stage-b-extra spec:pool,...]
"""
import argparse, hashlib, json, os, shutil, statistics, subprocess, sys, time, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d8b_sdecode_probe as p  # noqa: E402

CFG = "/mnt/c/ai_tools/ai-llm/strata_iq3s.json"
BAK = "/mnt/c/ai_tools/engine_check_bak_20261219/strata_iq3s.json"
CG = "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/ai.slice/ai-llm-iq3s.service"
PROMPTS = {
    "code": "Write one complete Python module implementing a thread-safe LRU cache with per-item TTL, type hints, docstrings and "
            "a background expiry sweeper, followed by a full pytest test suite with at least 12 tests. Output code only, no commentary; do not stop early.",
    "zh_prose": "請用繁體中文寫一篇約 1500 字的散文，題目是《雨夜裡的老城市》。要有細緻的感官描寫、段落完整、文氣流暢，不要列點，不要提早結束。",
    "json": "Output ONLY valid JSON (no markdown fence): an array of 40 objects describing fictional workstation hardware inventory items. "
            "Each object must have the fields id (string), name, category, specs (nested object with at least 4 keys), price_usd (number), "
            "tags (array of 3 strings), in_stock (boolean), and notes (a sentence). Do not stop early.",
}


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def rd(f):
    try:
        return open(f"{CG}/{f}").read().strip()
    except Exception:
        return None


def gib(f):
    v = rd(f); return round(int(v) / 2**30, 2) if v and v.isdigit() else None


def wait_ready(t=900):
    t0 = time.time()
    while time.time() - t0 < t:
        try:
            ok = all(urllib.request.urlopen(f"http://127.0.0.1:8080/{x}", timeout=5).status == 200 for x in ("v1/models", "health"))
            if ok:
                return round(time.time() - t0, 1)
        except Exception:
            pass
        time.sleep(2)
    return None


def apply(spec, pool):
    d = json.load(open(BAK)); a = d["args"]
    a[a.index("--spec") + 1] = str(spec); a[a.index("--pool-workers") + 1] = str(pool)
    json.dump(d, open(CFG, "w"), indent=2)


def restart():
    subprocess.run(["systemctl", "--user", "restart", "ai-llm-iq3s.service"], check=True, timeout=120)
    return wait_ready()


def measure(spec, pool):
    apply(spec, pool)
    ready = restart()
    row = {"spec": spec, "pool_workers": pool, "ready_s": ready, "ts": time.strftime("%H:%M:%S")}
    if ready is None:
        row["error"] = "engine not ready"; return row
    for _ in range(2):  # discarded warm-up (expert cache cold after restart)
        p.short_probe()
    row["ram_after_warm_gib"] = gib("memory.current"); peak = row["ram_after_warm_gib"] or 0
    row["types"] = {}
    for name, text in PROMPTS.items():
        runs = []
        for i in range(3):
            r = p.chat([{"role": "user", "content": text}], 1024)
            peak = max(peak, gib("memory.current") or 0)
            runs.append({k: r.get(k) for k in ("http", "completion_tokens", "predicted_per_second", "wall_tok_s", "finish_reason", "error")})
            print("RUN", spec, pool, name, json.dumps(runs[-1]), flush=True)
        pps = [x["predicted_per_second"] for x in runs if x.get("predicted_per_second")]
        row["types"][name] = {"runs": runs, "median": statistics.median(pps) if pps else None,
                              "min_tokens": min((x.get("completion_tokens") or 0) for x in runs)}
    meds = [t["median"] for t in row["types"].values() if t["median"]]
    row["mean_of_medians"] = round(statistics.mean(meds), 2) if len(meds) == 3 else None
    row["ram_peak_gib"] = peak; row["ram_end_gib"] = gib("memory.current")
    row["events"] = (rd("memory.events") or "").replace("\n", " ")
    row["psi"] = (rd("memory.pressure") or "").split("\n")[0]
    return row


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("outdir"); ap.add_argument("--stage-b-extra", default="")
    a = ap.parse_args(); os.makedirs(a.outdir, exist_ok=True)
    out = f"{a.outdir}/sweep.json"; rows = []
    save = lambda: json.dump({"baseline_sha256": sha(BAK), "rows": rows}, open(out, "w"), indent=1, ensure_ascii=False)
    try:
        for spec in (4, 2, 3, 6):
            rows.append(measure(spec, 15)); save()
        done = [r for r in rows if r.get("mean_of_medians")]
        best = max(done, key=lambda r: r["mean_of_medians"])["spec"]
        print("BEST_SPEC_STAGE_A", best, flush=True)
        for pool in (8, 12):
            rows.append(measure(best, pool)); save()
        for tok in [t for t in a.stage_b_extra.split(",") if t]:
            s, w = tok.split(":"); rows.append(measure(int(s), int(w))); save()
    finally:
        shutil.copyfile(BAK, CFG)
        subprocess.run(["systemctl", "--user", "restart", "ai-llm-iq3s.service"], timeout=120)
        ready = wait_ready()
        rows.append({"restored": True, "sha_equal_backup": sha(CFG) == sha(BAK), "ready_s": ready}); save()
        print("RESTORED", rows[-1], flush=True)


if __name__ == "__main__":
    main()
