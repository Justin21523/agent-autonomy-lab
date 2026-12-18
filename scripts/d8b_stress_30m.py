#!/usr/bin/env python3
"""M18-D8b step 3: 30-minute concurrent stress = H3 replay loop on RTX 5080 (ComfyUI) + iq3s short/long-context
probes on R9700 + (optional) one Spoke B Blender job through mcp-gateway, with a 10 s JSONL sampler.

  d8b_stress_30m.py <h3_graph.json> <outdir> [--minutes 30] [--blender-input GLB] [--long 32768,49152,65536]

Writes into <outdir>: samples.jsonl (every 10 s), h3_runs.jsonl, iq3s_runs.jsonl, blender_job.json, summary.json.
ComfyUI outputs go to output/d8b_stress/ and are deleted at the end.
"""
import argparse, json, os, random, re, shutil, statistics, subprocess, sys, threading, time, urllib.request, uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d8b_sdecode_probe as probe  # noqa: E402

COMFY = "http://127.0.0.1:8188"
COMFY_OUT = "/mnt/c/ai_tools/comfyui/output/d8b_stress"
CG = "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service"
UNITS = {}


def set_units(slice_name):
    """slice_name = ai.slice (8b-2 applied) or app.slice (control run without 8b-2)."""
    UNITS.clear()
    UNITS.update({"ai.slice": f"{CG}/ai.slice", "ai-llm-iq3s": f"{CG}/{slice_name}/ai-llm-iq3s.service",
                  "ai-comfyui": f"{CG}/{slice_name}/ai-comfyui.service", "mcp-gateway": f"{CG}/{slice_name}/mcp-gateway.service",
                  "app.slice": f"{CG}/app.slice", "user@1000": CG})
STOP = threading.Event()


def jl(path, obj, lock=threading.Lock()):
    with lock, open(path, "a") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def rd(p):
    try:
        return open(p).read()
    except Exception:
        return None


def kv(text):
    return {l.split()[0]: int(l.split()[1]) for l in (text or "").splitlines() if len(l.split()) == 2}


def psi(text):
    out = {}
    for l in (text or "").splitlines():
        parts = l.split(); out[parts[0]] = {k: float(v) for k, v in (x.split("=") for x in parts[1:])}
    return out


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20).stdout
    except Exception as e:
        return repr(e)


# ---------------------------------------------------------------- sampler (every 10 s)
def sampler(outdir, t_since):
    while not STOP.is_set():
        s = {"ts": time.strftime("%H:%M:%S"), "t": round(time.time(), 1)}
        for name, p in UNITS.items():
            if not os.path.isdir(p):
                s[name] = None; continue
            s[name] = {"current": int(rd(f"{p}/memory.current") or 0), "events": kv(rd(f"{p}/memory.events")),
                       "low": (rd(f"{p}/memory.low") or "").strip(), "pressure": psi(rd(f"{p}/memory.pressure")),
                       "swap": int(rd(f"{p}/memory.swap.current") or 0)}
        mi = kv(re.sub(r":|kB", "", rd("/proc/meminfo") or ""))
        s["meminfo_gib"] = {k: round(mi.get(k, 0) / 1048576, 2) for k in ("MemTotal", "MemAvailable", "Cached", "SwapFree", "Shmem")}
        vm = dict(l.split() for l in (rd("/proc/vmstat") or "").splitlines() if len(l.split()) == 2)
        s["vmstat"] = {k: int(vm.get(k, 0)) for k in ("pswpin", "pswpout", "pgmajfault", "workingset_refault_file")}  # D8b-5
        s["zram"] = sh("zramctl --raw --noheadings -o NAME,DATA,COMPR,TOTAL").strip()
        s["free"] = sh("free -m | sed -n 2,3p").strip()
        s["nvidia"] = sh("nvidia-smi --query-gpu=memory.used,utilization.gpu,temperature.gpu,power.draw --format=csv,noheader").strip()
        s["sys_psi"] = psi(rd("/proc/pressure/memory"))
        jo = sh(f"journalctl --since '{t_since}' --no-pager -o cat -u systemd-oomd")
        jk = sh(f"journalctl -k --since '{t_since}' --no-pager -o cat")
        s["oomd_kill_lines"] = sum(1 for l in jo.splitlines() if "Killed" in l or "kill" in l.lower())
        s["xid_lines"] = sum(1 for l in jk.splitlines() if "NVRM: Xid" in l)
        s["kernel_oom_lines"] = sum(1 for l in jk.splitlines() if "oom-kill" in l or "Out of memory" in l)
        s["plasmashell_alive"] = bool(sh("pgrep -x plasmashell").strip())
        s["brave_procs"] = len(sh("pgrep -f brave").split())
        jl(f"{outdir}/samples.jsonl", s)
        STOP.wait(10)


# ---------------------------------------------------------------- H3 loop (RTX 5080)
def comfy(method, path, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(COMFY + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def h3_once(graph, tag):
    g = json.loads(json.dumps(graph)); seed = random.SystemRandom().randrange(1, 2**63 - 1)
    for v in g.values():
        if v["class_type"] == "RandomNoise":
            v["inputs"]["noise_seed"] = seed
        if v["class_type"] in ("SaveVideo", "MiniMaxH3MotionContextSaveLatent"):
            v["inputs"]["filename_prefix"] = f"d8b_stress/{tag}"
    t0 = time.time()
    try:
        pid = comfy("POST", "/prompt", {"prompt": g, "client_id": str(uuid.uuid4())})["prompt_id"]
        while True:
            time.sleep(2)
            h = comfy("GET", f"/history/{pid}")
            if pid in h and h[pid].get("status", {}).get("status_str") in ("success", "error"):
                st = h[pid]["status"]; break
            if time.time() - t0 > 1200:
                return {"tag": tag, "seed": seed, "status": "timeout", "wall_s": round(time.time() - t0, 1)}
    except Exception as e:
        return {"tag": tag, "seed": seed, "status": "http_error", "error": repr(e)[:300], "wall_s": round(time.time() - t0, 1)}
    msgs = {m[0]: m[1] for m in st.get("messages", [])}
    a = msgs.get("execution_start", {}).get("timestamp"); b = (msgs.get("execution_success") or msgs.get("execution_error") or {}).get("timestamp")
    err = msgs.get("execution_error")
    return {"tag": tag, "seed": seed, "prompt_id": pid, "status": st.get("status_str"),
            "exec_s": round((b - a) / 1000, 2) if a and b else None, "wall_s": round(time.time() - t0, 1),
            "error": {k: err.get(k) for k in ("exception_type", "exception_message")} if err else None}


def h3_loop(graph, outdir, deadline):
    i = 0
    while time.time() < deadline and not STOP.is_set():
        i += 1; r = h3_once(graph, f"run{i:02d}"); r["ts"] = time.strftime("%H:%M:%S")
        jl(f"{outdir}/h3_runs.jsonl", r); print("H3", json.dumps(r), flush=True)
        if r["status"] != "success":
            time.sleep(10)


# ---------------------------------------------------------------- iq3s loop (R9700)
def iq3s_loop(outdir, deadline, long_sizes):
    i = 0
    while time.time() < deadline and not STOP.is_set():
        i += 1
        if i % 2 == 1:
            r = probe.short_probe(); r["kind"] = "short"
        else:
            n = long_sizes[(i // 2 - 1) % len(long_sizes)]
            r = probe.long_context_request(n, salt=uuid.uuid4().hex[:8]); r["kind"] = f"long_{n}"
        r["ts"] = time.strftime("%H:%M:%S"); r["i"] = i
        jl(f"{outdir}/iq3s_runs.jsonl", r); print("IQ3S", json.dumps(r), flush=True)


# ---------------------------------------------------------------- Blender job via mcp-gateway
def blender_job(outdir, inp):
    here = os.path.dirname(os.path.abspath(__file__))
    t0 = time.time()
    p = subprocess.run([f"{here}/d8b_blender_job.py", inp, f"d8b_stress_blender_{time.strftime('%H%M%S')}",
                        f"{outdir}/blender_job.json"], capture_output=True, text=True, timeout=7200)
    jl(f"{outdir}/blender_job.log.jsonl", {"rc": p.returncode, "wall_s": round(time.time() - t0, 1),
                                          "stdout": p.stdout[-2000:], "stderr": p.stderr[-3000:]})
    print("BLENDER", p.returncode, p.stdout[-500:], flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("graph"); ap.add_argument("outdir"); ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--blender-input"); ap.add_argument("--long", default="32768,49152,65536")
    ap.add_argument("--blender-delay", type=float, default=120)
    ap.add_argument("--slice", default="ai.slice", help="cgroup parent of the AI units (app.slice for the control run)")
    a = ap.parse_args()
    set_units(a.slice)
    os.makedirs(a.outdir, exist_ok=True)
    graph = json.load(open(a.graph)); long_sizes = [int(x) for x in a.long.split(",")]
    t_since = time.strftime("%Y-%m-%d %H:%M:%S"); t0 = time.time(); deadline = t0 + a.minutes * 60
    json.dump({"start": t_since, "minutes": a.minutes, "long": long_sizes, "blender_input": a.blender_input},
              open(f"{a.outdir}/run_meta.json", "w"), indent=1)
    ths = [threading.Thread(target=sampler, args=(a.outdir, t_since), daemon=True),
           threading.Thread(target=h3_loop, args=(graph, a.outdir, deadline)),
           threading.Thread(target=iq3s_loop, args=(a.outdir, deadline, long_sizes))]
    if a.blender_input:
        def delayed():
            time.sleep(a.blender_delay); blender_job(a.outdir, a.blender_input)
        ths.append(threading.Thread(target=delayed))
    for t in ths: t.start()
    for t in ths[1:]: t.join()
    time.sleep(12); STOP.set(); ths[0].join(timeout=30)
    # final journal scan + cleanup of ComfyUI outputs
    j = sh(f"journalctl --user --since '{t_since}' --no-pager -o short-iso -u ai-comfyui -u ai-llm-iq3s -u mcp-gateway | "
           "grep -iE 'out of memory|OutOfMemory|Traceback|Killed|oom' | tail -50")
    k = sh(f"journalctl --since '{t_since}' --no-pager -o short-iso | grep -iE 'systemd-oomd|NVRM: Xid|oom-kill|Out of memory' | tail -50")
    open(f"{a.outdir}/journal_hits.txt", "w").write("## user units\n" + j + "\n## system/kernel\n" + k)
    n_out = sum(len(f) for _, _, f in os.walk(COMFY_OUT)) if os.path.isdir(COMFY_OUT) else 0
    shutil.rmtree(COMFY_OUT, ignore_errors=True)
    json.dump({"start": t_since, "end": time.strftime("%Y-%m-%d %H:%M:%S"), "elapsed_min": round((time.time() - t0) / 60, 2),
               "comfy_output_files_cleaned": n_out}, open(f"{a.outdir}/run_end.json", "w"), indent=1)


if __name__ == "__main__":
    main()
