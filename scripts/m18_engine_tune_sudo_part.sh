#!/usr/bin/env bash
# M18-ENGINE-TUNE stage 2 (needs sudo only to stop/start h3-studio).
#
#   scripts/m18_engine_tune_sudo_part.sh --dry-run   # print the plan, check preconditions, change nothing
#   scripts/m18_engine_tune_sudo_part.sh             # run as justin in Konsole (NOT prefixed with sudo); ~45-60 min
#
# Part A  q6: stop h3-studio -> engine-switch q6 -> draft-mtp check -> code+prose sets (1 warm-up + n=3)
#             -> live sidecar contract --engine q6.  q6 launch flags are NOT changed (see report: b9235 has no
#             -cms / --reasoning-preserve, and the hf3u_q6_ctxcp0_* runs hold no usable speed data).
# Part B  iq3s-max only: drop-in zz-tune-memguard.conf (MemoryHigh=44G, MemoryMax=50G) -> stop ai-comfyui ->
#             ai-llm iq3s-max -> S-Decode + 64K/128K/200K (1 warm-up + n=3), memory.events `high` delta.
# Part C  (trap, always) start ai-comfyui, switch to iq3s, start h3-studio, D8B_CHECK.
# The drop-in STAYS after the run (the verdict is printed); remove it with scripts/rollback_engine_tune.sh.
# Untouched: ai.slice 54G, iq3s, ComfyUI flags/limits.  Evidence: reports/evidence_engine_tune/
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(dirname "$HERE"); EV=$ROOT/reports/evidence_engine_tune
DRY=0
case "${1:-}" in "") ;; --dry-run) DRY=1 ;; *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;; esac
[ "$(id -u)" = 0 ] && { echo "run as justin, not with sudo" >&2; exit 2; }
BAK=/mnt/c/ai_tools/engine_tune_bak_20261219
CG=/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service
DROPIN=$HOME/.config/systemd/user/ai-llm-iq3s-max.service.d/zz-tune-memguard.conf
LOG=$EV/sudo_part.log
PROBE=$HERE/m18_engine_tune_probe.py
active() { ai-llm status 2>/dev/null | sed -n 's/^active profile: \([a-z0-9-]*\).*/\1/p' | head -1; }
say() { echo "$*" | tee -a "$LOG"; }
run() { say "+ $*"; "$@" 2>&1 | tee -a "$LOG"; return "${PIPESTATUS[0]}"; }
queue_empty() {
  local q; q=$(curl -s -m 5 http://127.0.0.1:8188/queue)
  echo "$q" | grep -q '"queue_running": \[\]' && echo "$q" | grep -q '"queue_pending": \[\]'
}

d8b_check() {
  local ok=1
  chk() { if [ "$2" = "$3" ]; then echo "  OK   $1 = $3"; else echo "  FAIL $1 = $3 (want $2)"; ok=0; fi; }
  echo "D8b five items + core ports:"
  tr '\0' ' ' < "/proc/$(systemctl --user show -p MainPID --value ai-comfyui)/cmdline" 2>/dev/null | grep -q -- '--cache-none' \
    && echo "  OK   ai-comfyui cmdline has --cache-none" || { echo "  FAIL ai-comfyui lacks --cache-none"; ok=0; }
  chk "ai-comfyui MemoryHigh" 9663676416 "$(systemctl --user show -p MemoryHigh --value ai-comfyui)"
  chk "ai.slice MemoryMax" 57982058496 "$(systemctl --user show -p MemoryMax --value ai.slice)"
  chk "user.slice memory.low" 34359738368 "$(cat /sys/fs/cgroup/user.slice/memory.low 2>/dev/null)"
  chk "user-1000.slice memory.low" 34359738368 "$(cat /sys/fs/cgroup/user.slice/user-1000.slice/memory.low 2>/dev/null)"
  chk "user@1000.service memory.low" 34359738368 "$(cat $CG/memory.low 2>/dev/null)"
  chk "ai.slice memory.low" 34359738368 "$(cat $CG/ai.slice/memory.low 2>/dev/null)"
  chk "ai-llm-iq3s memory.low" 34359738368 "$(cat $CG/ai.slice/ai-llm-iq3s.service/memory.low 2>/dev/null)"
  chk "ai-llm-iq3s CPUWeight" 1000 "$(systemctl --user show -p CPUWeight --value ai-llm-iq3s)"
  chk "mcp-gateway CPUWeight" 50 "$(systemctl --user show -p CPUWeight --value mcp-gateway)"
  chk "active LLM profile" iq3s "$(active)"
  for port in 8080 8082 8188 8770; do
    ss -ltn "sport = :$port" 2>/dev/null | grep -q LISTEN && echo "  OK   :$port listening" || { echo "  FAIL :$port not listening"; ok=0; }
  done
  chk "h3-studio" active "$(systemctl is-active h3-studio.service)"
  [ $ok = 1 ] && echo "D8B_CHECK=ALL_OK" || echo "D8B_CHECK=FAILED"
}

KEEPALIVE=""
restore() {
  trap - EXIT INT TERM HUP
  say "== Part C: RESTORE =="
  run systemctl --user start ai-comfyui
  for _ in $(seq 1 90); do curl -s -o /dev/null -m 2 http://127.0.0.1:8188/queue && break; sleep 2; done
  run engine-switch iq3s
  [ "$(active)" = iq3s ] || run ai-llm iq3s
  run sudo systemctl start h3-studio.service
  [ -n "$KEEPALIVE" ] && kill "$KEEPALIVE" 2>/dev/null
  sleep 5
  d8b_check 2>&1 | tee "$EV/d8b_check_after_sudo_part.txt" | tee -a "$LOG"
}

if [ $DRY = 1 ]; then
  echo "== DRY RUN: nothing will be changed =="
  fail=0
  pre() { if eval "$2" >/dev/null 2>&1; then echo "  OK   $1"; else echo "  FAIL $1"; fail=1; fi; }
  pre "bash syntax" "bash -n '$0'"
  pre "probe parses" "python3 -c 'import ast,sys;ast.parse(open(sys.argv[1]).read())' '$PROBE'"
  pre "live contract test exists" "test -f '$ROOT/tests/test_sidecar_live_engine_contract.py'"
  pre "backup snapshot intact" "(cd $BAK && sha256sum -c SHA256SUMS --quiet)"
  pre "new engine-switch guard tests pass" "python3 '$ROOT/tests/test_engine_switch_guard.py'"
  pre "iq3s-max unit + memguard present" "test -f $HOME/.config/systemd/user/ai-llm-iq3s-max.service.d/memguard.conf"
  pre "iq3s-max tune drop-in not yet there" "test ! -e '$DROPIN'"
  pre "ComfyUI queue empty" "queue_empty"
  echo "  state: llm=$(active) h3-studio=$(systemctl is-active h3-studio.service) comfy=$(systemctl --user is-active ai-comfyui)"
  for s in "sudo -v (+ keep-alive), trap -> Part C on EXIT/INT/TERM/HUP" \
    "A: sudo systemctl stop h3-studio.service; queue check; engine-switch q6" \
    "A: journal draft-mtp check; $PROBE q6.json --mode server --groups code,prose" \
    "A: python3 tests/test_sidecar_live_engine_contract.py --engine q6 --out q6_contract.json" \
    "B: write $DROPIN (MemoryHigh=44G MemoryMax=50G); daemon-reload" \
    "B: systemctl --user stop ai-comfyui; ai-llm iq3s-max; $PROBE iq3smax.json --mode server --long 65536,131072,200000" \
    "C: start ai-comfyui; engine-switch iq3s; sudo start h3-studio; D8B_CHECK"; do echo "DRY: $s"; done
  [ $fail = 0 ] && echo "DRY_RUN=OK" || echo "DRY_RUN=FAILED"
  exit $fail
fi

mkdir -p "$EV"; : > "$LOG"
say "start $(date)"
(cd $BAK && sha256sum -c SHA256SUMS --quiet) || { say "backup snapshot broken - abort"; exit 1; }
queue_empty || { say "ComfyUI queue not empty/unreachable - abort (nothing changed)"; exit 1; }
sudo -v || exit 1
( while sleep 60; do sudo -n -v 2>/dev/null; done ) & KEEPALIVE=$!
trap restore EXIT INT TERM HUP

say "== Part A: q6 =="
run sudo systemctl stop h3-studio.service
queue_empty || { say "queue became busy - abort"; exit 1; }
if run engine-switch q6; then
  journalctl --user -u ai-llm-q6 --since '-10 min' --no-pager 2>/dev/null | grep -i -E 'draft|speculative|mtp' | head -30 > "$EV/q6_mtp_journal.txt"
  grep -q -i 'mtp' "$EV/q6_mtp_journal.txt" && say "draft-mtp: present in journal" || say "draft-mtp: NOT found in journal"
  python3 "$PROBE" "$EV/q6.json" --mode server --groups code,prose 2>&1 | tee "$EV/q6.log" | tee -a "$LOG"
  journalctl --user -u ai-llm-q6 --since '-60 min' --no-pager 2>/dev/null | grep 'draft acceptance' | tail -30 > "$EV/q6_acceptance_journal.txt"
  python3 "$ROOT/tests/test_sidecar_live_engine_contract.py" --engine q6 --out "$EV/q6_contract.json" 2>&1 | tee "$EV/q6_contract.log" | tee -a "$LOG"
  say "contract q6 rc=${PIPESTATUS[0]}"
else
  say "q6 switch failed - skipping Part A measurements"
fi

say "== Part B: iq3s-max memguard =="
printf '# M18-ENGINE-TUNE: relax iq3s-max only (mmap working set exceeded 35G). Rollback: scripts/rollback_engine_tune.sh\n[Service]\nMemoryHigh=44G\nMemoryMax=50G\n' > "$DROPIN"
run systemctl --user daemon-reload
run systemctl --user stop ai-comfyui
if run ai-llm iq3s-max; then
  say "iq3s-max MemoryHigh=$(systemctl --user show -p MemoryHigh --value ai-llm-iq3s-max) MemoryMax=$(systemctl --user show -p MemoryMax --value ai-llm-iq3s-max)"
  python3 "$PROBE" "$EV/iq3smax.json" --mode server --long 65536,131072,200000 --cgroup "$CG/ai.slice/ai-llm-iq3s-max.service" 2>&1 | tee "$EV/iq3smax.log" | tee -a "$LOG"
  python3 - "$EV/iq3smax.json" <<'EOF' | tee -a "$LOG"
import json, sys
d = json.load(open(sys.argv[1])); s, e = d["events_start"], d["events_end"]
high = e["high"] - s["high"]; sd = d["cases"]["sdecode"]["median_tok_s"]
print(f"VERDICT iq3s-max: high_delta={high} (before change: ~4400) sdecode_median={sd} (target >=50, before 49.1) "
      + ("PASS" if high <= 50 and sd >= 50 else "NOT_MET"))
EOF
else
  say "iq3s-max switch failed - removing tune drop-in"
  rm -f "$DROPIN"; systemctl --user daemon-reload
fi
say "measurements done $(date)"
