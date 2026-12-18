#!/usr/bin/env python3
"""M18-W1-02: prove no *effective* `ask` remains in opencode2 (unattended-safe).
Input: `opencode2 debug agents --standalone` JSON (path argv[1] or stdin-less live call).
Rules: last matching rule wins (verified empirically: a later `read * allow` overrode the built-in `read *.env ask`).
An `ask` rule is inert if a later rule matches the same action + same resource string (shadowed) -- we also probe
representative concrete resources per ask rule and report the effective effect."""
import fnmatch, json, subprocess, sys
raw = open(sys.argv[1]).read() if len(sys.argv) > 1 else subprocess.run(
    ["opencode2", "debug", "agents", "--standalone"], capture_output=True, text=True, cwd="/tmp").stdout
agents = json.loads(raw)
PROBES = {"*.env": ["/p/.env", "/p/a.env", "/p/sub/prod.env"], "*.env.*": ["/p/.env.local", "/p/.env.production"]}
def eff(rules, action, res):
    e = None
    for r in rules:
        if fnmatch.fnmatchcase(action, r["action"]) and fnmatch.fnmatchcase(res, r["resource"]): e = r["effect"]
    return e
bad = []; rows = []
for a in agents:
    rules = a["permissions"]
    raw_ask = [r for r in rules if r["effect"] == "ask"]
    eff_ask = []
    for r in raw_ask:
        for p in PROBES.get(r["resource"], [r["resource"].replace("*", "x")]):
            if eff(rules, r["action"], p) == "ask": eff_ask.append((r["action"], p))
    rows.append((a["id"], len(raw_ask), len(eff_ask)))
    if eff_ask: bad.append((a["id"], eff_ask))
for r in rows: print("%-12s raw_ask_rules=%d effective_ask=%d" % r)
print("RESULT:", "FAIL effective ask remains: %s" % bad if bad else "PASS: 0 effective ask rules in %d agents" % len(agents))
sys.exit(1 if bad else 0)
