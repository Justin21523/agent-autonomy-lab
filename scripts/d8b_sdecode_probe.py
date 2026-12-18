#!/usr/bin/env python3
"""M18-D8b: iq3s S-Decode probe (fixed long-output prompt, temperature=0, enable_thinking=false, max_tokens=1536).

Records server timings.predicted_per_second (decode) and wall tok/s (completion_tokens / wall).
Also exposes long_context_request() for the D8b stress run (32K-64K prompt tokens).

usage: d8b_sdecode_probe.py <out.json> [--runs 3] [--port 8080]
"""
import argparse, json, statistics, time, urllib.request

PROMPT = ("Write a long, detailed technical manual chapter titled 'Maintaining a Home Workstation Cooling System'. "
          "Cover, in numbered sections: airflow planning, fan curves, dust filters, thermal paste replacement, "
          "liquid cooling loops, GPU undervolting, monitoring tools, seasonal maintenance, troubleshooting noise, "
          "and a final checklist. Write at least 1500 words of continuous prose with full paragraphs; do not stop early.")


def chat(messages, max_tokens, port=8080, timeout=1800):
    body = {"model": "qwen-local", "messages": messages, "max_tokens": max_tokens, "temperature": 0,
            "stream": False, "chat_template_kwargs": {"enable_thinking": False}, "enable_thinking": False}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, d = r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"http": e.code, "wall_s": round(time.time() - t0, 2), "error": e.read()[:300].decode("replace")}
    except Exception as e:
        return {"http": None, "wall_s": round(time.time() - t0, 2), "error": repr(e)[:300]}
    wall = time.time() - t0
    u, t = d.get("usage", {}), d.get("timings", {})
    ct = u.get("completion_tokens")
    return {"http": status, "wall_s": round(wall, 2), "prompt_tokens": u.get("prompt_tokens"), "completion_tokens": ct,
            "predicted_per_second": t.get("predicted_per_second"), "prompt_per_second": t.get("prompt_per_second"),
            "predicted_n": t.get("predicted_n"), "prompt_n": t.get("prompt_n"),
            "wall_tok_s": round(ct / wall, 2) if ct else None,
            "finish_reason": (d.get("choices") or [{}])[0].get("finish_reason")}


def short_probe(port=8080):
    return chat([{"role": "user", "content": PROMPT}], 1536, port)


def long_context_request(target_tokens, port=8080, salt=""):
    # ~1 token per 4 chars of this filler; distinct salt defeats the prompt cache between requests
    para = ("Log entry {i} ({salt}): the render node reported fan speed {f} rpm, GPU temperature {t} C, "
            "queue depth {q}, and memory headroom {m} GiB; no anomalies were flagged by the watchdog. ")
    parts, i = [], 0
    while len(parts) * 52 < target_tokens:  # measured ~52 tokens/paragraph (42904 tok for 1076 paras)
        parts.append(para.format(i=i, salt=salt, f=900 + i % 700, t=40 + i % 35, q=i % 9, m=3 + i % 20)); i += 1
    msg = ("Below is a long maintenance log.\n\n" + "".join(parts) +
           "\n\nQuestion: summarise in about 200 words the temperature range and any patterns you notice.")
    return chat([{"role": "user", "content": msg}], 300, port)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--port", type=int, default=8080); a = ap.parse_args()
    runs = []
    for i in range(a.runs):
        r = short_probe(a.port); r["run"] = i + 1; print(json.dumps(r), flush=True); runs.append(r)
    pps = [r["predicted_per_second"] for r in runs if r.get("predicted_per_second")]
    wts = [r["wall_tok_s"] for r in runs if r.get("wall_tok_s")]
    res = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "port": a.port, "max_tokens": 1536, "temperature": 0,
           "enable_thinking": False, "runs": runs,
           "median_predicted_per_second": statistics.median(pps) if pps else None,
           "median_wall_tok_s": statistics.median(wts) if wts else None,
           "all_ge_1024_tokens": all((r.get("completion_tokens") or 0) >= 1024 for r in runs)}
    json.dump(res, open(a.out, "w"), indent=1); print(json.dumps({k: v for k, v in res.items() if k != "runs"}))


if __name__ == "__main__":
    main()
