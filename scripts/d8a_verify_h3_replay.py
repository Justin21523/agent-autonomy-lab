#!/usr/bin/env python3
"""M18-D8a-VERIFY: H3 ComfyUI regression via direct replay of the M13-6e reference graph.

Why: the formal driver (ops/acceptance/m2s3c2_group.py) is now blocked by h3-studio's production prompt
contract (409 H3_PROMPT_CONTRACT_AUDIT_FAILED: SHADOW_ORIGIN) before anything reaches ComfyUI. Fixing that
is an H3 code change (needs approval), so this script replays the exact ComfyUI API graph embedded in
candidate #78 (the M13-6e warm run 3, 90.94 s) directly on :8188.

Only two fields change per run: RandomNoise.noise_seed (fresh seed, like each H3 reroll; also defeats the
ComfyUI cache) and the SaveVideo / latent filename_prefix (moved to d8a_verify/ so nothing lands in the
h3_studio candidate tree). Metric = ComfyUI execution_start .. execution_success from /history (same as H3).

usage: d8a_verify_h3_replay.py <graph.json> <out.json> --cold-restart --warm 3
"""
import argparse, json, random, subprocess, time, urllib.request, uuid

COMFY = "http://127.0.0.1:8188"


def http(method, path, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(COMFY + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def wait_ready(limit=300):
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            http("GET", "/system_stats", timeout=3)
            return round(time.time() - t0, 1)
        except Exception:
            time.sleep(1)
    raise SystemExit("ComfyUI not ready")


def run_once(graph, tag):
    g = json.loads(json.dumps(graph))
    seed = random.SystemRandom().randrange(1, 2**63 - 1)
    for k, v in g.items():
        ct = v["class_type"]
        if ct == "RandomNoise":
            v["inputs"]["noise_seed"] = seed
        if ct in ("SaveVideo", "MiniMaxH3MotionContextSaveLatent"):
            v["inputs"]["filename_prefix"] = f"d8a_verify/h3_replay/{tag}"
    t_submit = time.time()
    pid = http("POST", "/prompt", {"prompt": g, "client_id": str(uuid.uuid4())})["prompt_id"]
    while True:
        time.sleep(2)
        h = http("GET", f"/history/{pid}")
        if pid in h and h[pid].get("status", {}).get("completed") is not None:
            st = h[pid]["status"]
            if st.get("status_str") in ("success", "error"):
                break
    msgs = {m[0]: m[1] for m in st.get("messages", [])}
    t_start = msgs.get("execution_start", {}).get("timestamp")
    t_end = (msgs.get("execution_success") or msgs.get("execution_error") or {}).get("timestamp")
    exec_s = round((t_end - t_start) / 1000.0, 2) if t_start and t_end else None
    err = msgs.get("execution_error")
    outs = [f.get("filename") for o in h[pid].get("outputs", {}).values() for k2 in ("images", "videos", "gifs", "audio")
            for f in o.get(k2, []) if isinstance(f, dict)]
    return {"tag": tag, "prompt_id": pid, "seed": seed, "status": st.get("status_str"), "exec_s": exec_s,
            "wall_s": round(time.time() - t_submit, 2), "outputs": outs,
            "error": {k: err.get(k) for k in ("exception_type", "exception_message")} if err else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("graph"); ap.add_argument("out")
    ap.add_argument("--cold-restart", action="store_true"); ap.add_argument("--warm", type=int, default=3)
    a = ap.parse_args()
    graph = json.load(open(a.graph))
    rec = {"graph": a.graph, "journal_since": time.strftime("%Y-%m-%d %H:%M:%S"), "runs": []}
    if a.cold_restart:
        subprocess.run(["systemctl", "--user", "restart", "ai-comfyui"], check=True)
        rec["ready_after_restart_s"] = wait_ready()
    tags = (["cold"] if a.cold_restart else []) + [f"warm{i+1}" for i in range(a.warm)]
    for tag in tags:
        r = run_once(graph, tag)
        print(json.dumps(r, ensure_ascii=False), flush=True)
        rec["runs"].append(r)
    j = subprocess.run(["journalctl", "--user", "-u", "ai-comfyui", "--since", rec["journal_since"], "--no-pager"],
                       capture_output=True, text=True).stdout
    rec["comfy_log_hits"] = [l for l in j.splitlines() if any(s in l for s in
                             ("PTX", "ptx", "nvJitLink", "nvjitlink", "CUDA error", "out of memory", "OutOfMemory", "Traceback"))]
    k = subprocess.run(["journalctl", "-k", "--since", rec["journal_since"], "--no-pager"], capture_output=True, text=True).stdout
    rec["kernel_hits"] = [l for l in k.splitlines() if any(s in l for s in ("Xid", "oom-kill", "Out of memory"))]
    json.dump(rec, open(a.out, "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
