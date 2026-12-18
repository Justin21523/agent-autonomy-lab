#!/usr/bin/env python3
"""ADR-001 hidden grader: differential test of agent's vlm_qc_verdict.py vs reference. Usage: grader.py <run_dir>"""
import sys, os, json, itertools, importlib.util
here = os.path.dirname(os.path.abspath(__file__))
def load(p, n):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
ref = load(os.path.join(here, "reference_verdict.py"), "ref")
run = sys.argv[1]
mod = load(os.path.join(run, "src/asset_factory/vlm_qc_verdict.py"), "agent")
fails = []
import signal
class _TO(Exception): pass
def _h(*a): raise _TO()
signal.signal(signal.SIGALRM, _h)
def chk(name, a, b):
    if a != b: fails.append((name, a, b))
def call(name, fn, *a):
    signal.alarm(5)
    try: return fn(*a)
    except _TO: fails.append((name, "TIMEOUT>5s", None)); return "__TIMEOUT__"
    except Exception as e: return ("EXC", type(e).__name__)
    finally: signal.alarm(0)
for c in ["CONJUNCTIVE_FIELDS", "RETRY_ACTIONS", "ACTION_COST", "REQUIRED_ACTION"]:
    chk(c, getattr(mod, c, None), getattr(ref, c))
texts = ['```json\n{"a": true}\n```', 'prefix {"a": {"b": "}"}} suffix', "no json here", "", '{"a": 1', 'x {bad} {"ok": [1,2]} y',
         '```JSON\n{"s": "q\\"}"}\n```', '{"a":1}{"b":2}', 'text {"a": {"b": 1}', '{"a": "\\\\"}']
for t in texts: chk(("extract", t), call(("extract",t), mod.extract_json_object, t), ref.extract_json_object(t))
F = ref.CONJUNCTIVE_FIELDS
base = {f: True for f in F}; base.update(confidence=0.9, defects=[], retry_action="NONE", prompt_patch="", overall_pass=True)
raws = [dict(base)]
for f in F: r = dict(base); r[f] = False; raws.append(r)
for f in F: r = dict(base); del r[f]; raws.append(r)
for v in ["yes", "No", "PASS", "fail", "1", 0, 1, 2, "maybe", None, [], 0.5]:
    r = dict(base); r[F[0]] = v; raws.append(r)
for c in [None, "0.5", "abc", 1.5, -0.1, 0, 1, True]:
    r = dict(base); r["confidence"] = c; raws.append(r)
for d in ["bad", "", [1, "a"], {"x": 1}, None]:
    r = dict(base); r["defects"] = d; raws.append(r)
for a in ["rerig_only", " REGENERATE_3D ", "BOGUS", None, 3]:
    r = dict(base); r["retry_action"] = a; raws.append(r)
r = dict(base); del r["retry_action"]; raws.append(r)
r = dict(base); r["overall_pass"] = "yes"; r["prompt_patch"] = 7; raws.append(r)
for raw in raws: chk(("validate", json.dumps(raw, default=str)), mod.validate_verdict(raw), ref.validate_verdict(raw))
for bits in itertools.product([True, False], repeat=len(F)):
    for conf in (0.5, 0.8, 0.95):
        for t1 in (True, False):
            for claim in (True, False, None):
                v = dict(zip(F, bits)); v["confidence"] = conf; v["overall_pass_vlm"] = claim
                chk(("enforce", bits, conf, t1, claim), mod.enforce_conjunction(v, t1, 0.8), ref.enforce_conjunction(v, t1, 0.8))
chk("enforce_empty", mod.enforce_conjunction({}, True, 0.8), ref.enforce_conjunction({}, True, 0.8))
print(f"GRADER cases_failed={len(fails)}")
for f in fails[:8]: print("FAIL", f)
sys.exit(1 if fails else 0)
