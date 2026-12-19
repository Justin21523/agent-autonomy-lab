#!/usr/bin/env python3
"""M18-ENGINE-CHECK: per-profile S-Decode (n=3 median) + long-context curve + RAM/VRAM sampling.

Same calibre as d8b_sdecode_probe.py / d8b_highctx_probe.py (fixed prompt, temperature=0, enable_thinking=false,
server-side timings.predicted_per_second). Long prompts use d8b_highctx_probe.build() with a fresh salt per request.
`--sizes` are *actual* prompt-token targets; the filler paragraph is ~1.105x the nominal (D8b measured 36.2K for 32768),
so the nominal is divided by --ratio. Every request records actual prompt_tokens and prefill tok/s.

usage: m18_engine_check_probe.py <profile> <out.json> [--sizes 32768,65536] [--runs 3] [--port 8080] [--no-short]
"""
import argparse, json, os, subprocess, sys, threading, time, uuid, statistics

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d8b_sdecode_probe as p  # noqa: E402
import d8b_highctx_probe as hc  # noqa: E402

CG = "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/ai.slice"
VRAM = "/sys/class/drm/card1/device/mem_info_vram_used"  # R9700 (1002:7551)
GTT = "/sys/class/drm/card1/device/mem_info_gtt_used"


def chat_stream(messages, max_tokens, port=8080, timeout=3600, extra=None):
    """vllm exposes no `timings`: stream, then decode tok/s = (completion_tokens-1)/(t_last_content - t_first_content),
    prefill tok/s = prompt_tokens / TTFT.  Same fixed params as p.chat (temperature=0, enable_thinking=false)."""
    import urllib.request
    body = {"model": "qwen-local", "messages": messages, "max_tokens": max_tokens, "temperature": 0, "stream": True,
            "stream_options": {"include_usage": True}, "chat_template_kwargs": {"enable_thinking": False}, "enable_thinking": False}
    body.update(extra or {})
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time(); t_first = t_last = None; usage = {}; fr = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line.endswith("[DONE]"):
                    continue
                d = json.loads(line[5:])
                if d.get("usage"):
                    usage = d["usage"]
                for c in d.get("choices") or []:
                    dl = c.get("delta") or {}
                    if dl.get("content") or dl.get("reasoning_content") or dl.get("reasoning"):
                        now = time.time(); t_first = t_first or now; t_last = now
                    fr = c.get("finish_reason") or fr
    except Exception as e:
        return {"http": None, "wall_s": round(time.time() - t0, 2), "error": repr(e)[:300]}
    wall = time.time() - t0; ct = usage.get("completion_tokens"); pt = usage.get("prompt_tokens")
    dec = (ct - 1) / (t_last - t_first) if ct and t_first and t_last and t_last > t_first else None
    ttft = (t_first - t0) if t_first else None
    return {"http": 200, "wall_s": round(wall, 2), "prompt_tokens": pt, "completion_tokens": ct, "ttft_s": round(ttft, 2) if ttft else None,
            "predicted_per_second": round(dec, 2) if dec else None, "prompt_per_second": round(pt / ttft, 1) if pt and ttft else None,
            "wall_tok_s": round(ct / wall, 2) if ct else None, "finish_reason": fr, "method": "client_stream"}


def rd(path):
    try:
        return open(path).read().strip()
    except Exception:
        return None


def cgroup_dir(profile):
    if profile == "fast":  # vllm runs in a podman libpod scope, not the unit cgroup
        try:
            path = subprocess.run(["podman", "inspect", "ai-llm-fast", "--format", "{{.State.CgroupPath}}"],
                                  capture_output=True, text=True, timeout=15).stdout.strip()
            if path:
                return "/sys/fs/cgroup" + path if not path.startswith("/sys") else path
        except Exception:
            pass
        return None
    return f"{CG}/ai-llm-{profile}.service"


class Sampler(threading.Thread):
    def __init__(self, cgdir, every=2.0):
        super().__init__(daemon=True); self.cgdir, self.every = cgdir, every; self.stop = threading.Event()
        self.ram_max = self.vram_max = self.gtt_max = 0; self.n = 0

    def snap(self):
        r = int(rd(f"{self.cgdir}/memory.current") or 0) if self.cgdir else 0
        v = int(rd(VRAM) or 0); g = int(rd(GTT) or 0)
        self.ram_max, self.vram_max, self.gtt_max = max(self.ram_max, r), max(self.vram_max, v), max(self.gtt_max, g)
        self.n += 1

    def run(self):
        while not self.stop.is_set():
            self.snap(); self.stop.wait(self.every)

    def result(self):
        self.snap()
        return {"ram_peak_gib": round(self.ram_max / 2**30, 2), "vram_peak_gib": round(self.vram_max / 2**30, 2),
                "gtt_peak_gib": round(self.gtt_max / 2**30, 2), "samples": self.n}


def state(cgdir):
    d = {"vram_gib": round(int(rd(VRAM) or 0) / 2**30, 2), "gtt_gib": round(int(rd(GTT) or 0) / 2**30, 2)}
    if cgdir:
        d["ram_gib"] = round(int(rd(f"{cgdir}/memory.current") or 0) / 2**30, 2)
        d["psi"] = (rd(f"{cgdir}/memory.pressure") or "").split("\n")[0]
        d["events"] = (rd(f"{cgdir}/memory.events") or "").replace("\n", " ")
    return d


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("profile"); ap.add_argument("out")
    ap.add_argument("--sizes", default=""); ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--port", type=int, default=8080); ap.add_argument("--no-short", action="store_true")
    ap.add_argument("--ratio", type=float, default=1.105)
    ap.add_argument("--stream", action="store_true", help="client-side streaming decode rate (engines without server timings, e.g. vllm)")
    a = ap.parse_args()
    cgdir = cgroup_dir(a.profile)
    res = {"profile": a.profile, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "cgroup": cgdir, "idle": state(cgdir), "short": [], "long": []}
    print("IDLE", json.dumps(res["idle"]), flush=True)
    if not a.no_short:
        s = Sampler(cgdir); s.start()
        for i in range(a.runs):
            r = (chat_stream([{"role": "user", "content": p.PROMPT}], 1536, a.port) if a.stream else p.short_probe(a.port)); r["run"] = i + 1; res["short"].append(r); print("SHORT", json.dumps(r), flush=True)
        s.stop.set(); res["short_resources"] = s.result()
        pps = [r["predicted_per_second"] for r in res["short"] if r.get("predicted_per_second")]
        res["short_median_predicted_per_second"] = statistics.median(pps) if pps else None
        res["short_all_ge_1024"] = all((r.get("completion_tokens") or 0) >= 1024 for r in res["short"])
        print("MEDIAN", res["short_median_predicted_per_second"], flush=True)
    for n in [int(x) for x in a.sizes.split(",") if x]:
        s = Sampler(cgdir); s.start()
        msgs = [{"role": "user", "content": hc.build(int(n / a.ratio), uuid.uuid4().hex[:8])}]
        r = chat_stream(msgs, 1024, a.port) if a.stream else p.chat(msgs, 1024, a.port, timeout=3600)
        s.stop.set(); r.update({"target": n, "resources": s.result(), "after": state(cgdir)})
        res["long"].append(r); print("LONG", json.dumps(r), flush=True)
        json.dump(res, open(a.out, "w"), indent=1)
    res["final"] = state(cgdir)
    json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
