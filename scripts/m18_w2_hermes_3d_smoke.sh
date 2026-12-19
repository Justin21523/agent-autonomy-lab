#!/usr/bin/env bash
# M18-W2 regression gate (must be re-run after W2-02 upgrades Hermes v0.23.6 -> v1.0.2).
# hermes-local (llm-local/iq3s, local only) does one real 3D Factory task through :8770/mcp/3d_factory:
# search_tools -> call_tool(search_3d_assets) and call_tool(run_deterministic_gates). Read-only, no GPU generation.
# Only the 3d_factory toolset is offered (-z skips approval prompts), and the whole Hermes process tree runs under
# strace -f so any non-loopback connection or DNS query fails the gate. Exit 0 = PASS.
#   scripts/m18_w2_hermes_3d_smoke.sh [output-dir]
set -uo pipefail
ROOT=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
AUDIT_TOOL=/mnt/c/ai_projects/3d-factory/scripts/net_tree_audit.py
OUT=${1:-$ROOT/agent_work/w2_hermes_3d_smoke/$(date +%Y%m%d_%H%M%S)}
mkdir -p "$OUT" || exit 2
rm -f "$OUT/rc"    # M18-W2-02a: a stale rc from a reused output dir ended the trace after 5 s
# The raw trace holds loopback payloads (Bearer tokens), so it lives in a private temp dir and is always removed.
TMP=$(mktemp -d) || exit 2
trap 'rm -rf "$TMP"' EXIT
command -v strace >/dev/null || { echo "FAIL: strace not found"; exit 2; }
LOG=/mnt/c/ai_projects/agent_audit/gateway_$(date +%Y%m%d).jsonl
START=$(date +%s)

PROMPT='Use the 3d_factory MCP tools only. First call search_tools to find the right tools, then use call_tool to run both:
1) search_3d_assets with query "lantern" and top_k 3
2) run_deterministic_gates with baseline_snapshot {"TIME_LIMIT_S": 90, "PICKUP_RADIUS": 1.0} and current_constants {"TIME_LIMIT_S": 90, "PICKUP_RADIUS": 1.0}
Then report the asset ids found and whether the gates passed.'

echo "hermes: $(hermes --version 2>/dev/null | head -1)"
# hermes-local leaves its own temporary gateway running (idle-exit) and `strace -f` would wait for it, so strace is told to
# detach (-I 1 lets SIGTERM through) a few seconds after hermes-local itself has returned.
MCP_PROFILE=3d_factory PYTHONDONTWRITEBYTECODE=1 \
  strace -I 1 -f -yy -s 256 -e trace=connect,sendto,sendmsg,sendmmsg,execve -o "$TMP/hermes.trace" \
  bash -c 'timeout 600 "$HOME/.local/bin/hermes-local" -t 3d_factory -z "$1" >"$2/hermes_stdout.txt" 2>"$2/hermes_stderr.txt"; echo $? >"$2/rc"' \
  _ "$PROMPT" "$OUT" &
SPID=$!
for _ in $(seq 1 620); do [ -s "$OUT/rc" ] && break; kill -0 $SPID 2>/dev/null || break; sleep 1; done
sleep 5
kill -TERM $SPID 2>/dev/null; wait $SPID 2>/dev/null
RC=$(cat "$OUT/rc" 2>/dev/null || echo 124)
echo "hermes rc=$RC"
cat "$OUT/hermes_stdout.txt"
python3 "$AUDIT_TOOL" "$TMP/hermes.trace" >"$OUT/net_audit.json"; NET=$?
# M18-W2-02a: execve audit from the same raw trace (only counts are kept): Hermes must never call `gh auth token`.
EXECS=$(grep -cE 'execve\("' "$TMP/hermes.trace")
GH_ANY=$(grep -cE 'execve\("([^"]*/)?gh", ' "$TMP/hermes.trace")
GH_TOKEN_CALLS=$(grep -E 'execve\("' "$TMP/hermes.trace" | grep -cE '"([^"]*/)?gh", "auth", "token"|gh auth token')
printf '{"execve_lines": %d, "gh_execs": %d, "gh_auth_token": %d}\n' "$EXECS" "$GH_ANY" "$GH_TOKEN_CALLS" | tee "$OUT/exec_audit.json"

python3 - "$LOG" "$START" "$OUT" "$RC" "$NET" <<'PY'
import json, sys
log, start, out, rc, net = sys.argv[1], float(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
recs = [r for r in map(json.loads, open(log)) if r["ts"] >= start - 1 and r["client"] == "hermes-local" and r["group"] == "3d_factory"]
with open(f"{out}/gateway_audit.jsonl", "w") as f:
    f.writelines(json.dumps(r) + "\n" for r in recs)
ok = {r["tool"] for r in recs if r["ok"]}
audit = json.load(open(f"{out}/net_audit.json"))
checks = {"hermes_exit_0": rc == 0,
          "client=hermes-local search_tools": "search_tools" in ok,
          "client=hermes-local call_tool": "call_tool" in ok,
          "search_3d_assets ok": "search_3d_assets" in ok,
          "run_deterministic_gates ok": "run_deterministic_gates" in ok,
          "zero external traffic": net == 0,
          "zero `gh auth token` execve": (lambda e: e["execve_lines"] > 0 and e["gh_auth_token"] == 0)(json.load(open(f"{out}/exec_audit.json")))}
for k, v in checks.items():
    print(f"{'PASS' if v else 'FAIL'}  {k}")
print("audit records:", [(r["tool"], r.get("target"), r["ok"]) for r in recs])
if net:
    print("net violations:", json.dumps({k: audit[k] for k in ("external", "proxy_sink", "dns")})[:1500])
print("W2_HERMES_3D_SMOKE=" + ("PASS" if all(checks.values()) else "FAIL"), "| evidence:", out)
sys.exit(0 if all(checks.values()) else 1)
PY
