#!/usr/bin/env python3
"""M18-D8b-4: isolated high-context iq3s check (no ComfyUI / Blender load).

Sends ~64K, ~128K, ~200K-token prompts (filler log + question) and asks for a long answer
(max_tokens=1024, temperature=0, enable_thinking=false). Records server timings + iq3s cgroup state.

usage: d8b_highctx_probe.py <out.json> [--sizes 65536,131072,204800]
"""
import argparse, json, os, sys, time, uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d8b_sdecode_probe as p  # noqa: E402

CG = "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/ai.slice/ai-llm-iq3s.service"


def cg():
    rd = lambda f: open(f"{CG}/{f}").read()
    return {"cur_gib": round(int(rd("memory.current")) / 2**30, 2), "psi": rd("memory.pressure").split("\n")[0],
            "events": rd("memory.events").replace("\n", " ").strip()}


def build(target, salt):
    para = ("Log entry {i} ({salt}): the render node reported fan speed {f} rpm, GPU temperature {t} C, "
            "queue depth {q}, and memory headroom {m} GiB; no anomalies were flagged by the watchdog. ")
    parts, i = [], 0
    while len(parts) * 52 < target:
        parts.append(para.format(i=i, salt=salt, f=900 + i % 700, t=40 + i % 35, q=i % 9, m=3 + i % 20)); i += 1
    return ("Below is a long maintenance log.\n\n" + "".join(parts) +
            "\n\nTask: write a detailed report of at least 900 words about this log: describe the temperature, "
            "fan-speed and memory-headroom ranges, any periodic patterns, and give ten numbered maintenance "
            "recommendations with a full paragraph each. Do not stop early.")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("--sizes", default="65536,131072,204800")
    a = ap.parse_args()
    res = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "runs": []}
    for n in [int(x) for x in a.sizes.split(",")]:
        before = cg()
        r = p.chat([{"role": "user", "content": build(n, uuid.uuid4().hex[:8])}], 1024, timeout=3600)
        r.update({"target": n, "cg_before": before, "cg_after": cg()})
        print(json.dumps(r), flush=True); res["runs"].append(r)
    json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
