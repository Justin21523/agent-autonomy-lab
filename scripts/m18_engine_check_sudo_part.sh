#!/usr/bin/env bash
# M18-ENGINE-CHECK sudo part: measure q6 and iq3s-max (guards need h3-studio.service + ComfyUI stopped), then restore everything.
#
#   scripts/m18_engine_check_sudo_part.sh --dry-run   # print the plan, change nothing
#   scripts/m18_engine_check_sudo_part.sh             # run as justin in Konsole (NOT prefixed with sudo); asks sudo password once for h3-studio
#
# Order: stop h3-studio (sudo) ONLY, ComfyUI stays up (engine-switch fail-closes when :8188/queue is unreachable) ->
# engine-switch q6 (S-Decode n=3, 32K/64K/100K, RAM/VRAM, launch-flag check,
# :8082 budget=512 vs none) -> ai-llm iq3s-max (S-Decode n=3, 64K/128K/200K, RAM/VRAM) -> stop ai-comfyui (only iq3s-max's own guard needs it gone; engine-switch has no iq3s-max) ->
# [trap] start ai-comfyui, wait :8188, engine-switch iq3s, start h3-studio, verify D8b five items.  The trap runs on success, failure, Ctrl-C and SIGTERM; nothing is killed, only clean stop/start.
# Evidence -> reports/evidence_engine_check/{q6,iq3s-max,budget_q6,q6_flags,sudo_part}.*   Total ~25-35 min.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); EV=$HERE/../reports/evidence_engine_check; mkdir -p "$EV"
DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1
LOG=$EV/sudo_part.log
run() { if [ $DRY = 1 ]; then echo "DRY: $*"; else echo "+ $*" | tee -a "$LOG"; "$@" 2>&1 | tee -a "$LOG"; return "${PIPESTATUS[0]}"; fi; }

d8b_check() {
  local ok=1 cg=/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service
  chk() { if [ "$2" = "$3" ]; then echo "  OK   $1 = $3"; else echo "  FAIL $1 = $3 (want $2)"; ok=0; fi; }
  echo "D8b five items + core ports:"
  tr '\0' ' ' < "/proc/$(systemctl --user show -p MainPID --value ai-comfyui)/cmdline" 2>/dev/null | grep -q -- '--cache-none' \
    && echo "  OK   ai-comfyui cmdline has --cache-none" || { echo "  FAIL ai-comfyui lacks --cache-none"; ok=0; }
  chk "ai-comfyui MemoryHigh" 9663676416 "$(systemctl --user show -p MemoryHigh --value ai-comfyui)"
  chk "ai.slice MemoryMax" 57982058496 "$(systemctl --user show -p MemoryMax --value ai.slice)"
  chk "user.slice memory.low" 34359738368 "$(cat /sys/fs/cgroup/user.slice/memory.low 2>/dev/null)"
  chk "user-1000.slice memory.low" 34359738368 "$(cat /sys/fs/cgroup/user.slice/user-1000.slice/memory.low 2>/dev/null)"
  chk "user@1000.service memory.low" 34359738368 "$(cat $cg/memory.low 2>/dev/null)"
  chk "ai.slice memory.low" 34359738368 "$(cat $cg/ai.slice/memory.low 2>/dev/null)"
  chk "ai-llm-iq3s memory.low" 34359738368 "$(cat $cg/ai.slice/ai-llm-iq3s.service/memory.low 2>/dev/null)"
  chk "ai-llm-iq3s CPUWeight" 1000 "$(systemctl --user show -p CPUWeight --value ai-llm-iq3s)"
  chk "mcp-gateway CPUWeight" 50 "$(systemctl --user show -p CPUWeight --value mcp-gateway)"
  chk "active LLM profile" iq3s "$(ai-llm status 2>/dev/null | sed -n 's/^active profile: \([a-z0-9-]*\).*/\1/p' | head -1)"
  for port in 8080 8082 8188 8770; do
    ss -ltn "sport = :$port" 2>/dev/null | grep -q LISTEN && echo "  OK   :$port listening" || { echo "  FAIL :$port not listening"; ok=0; }
  done
  chk "h3-studio" active "$(systemctl is-active h3-studio.service)"
  [ $ok = 1 ] && echo "D8B_CHECK=ALL_OK" || echo "D8B_CHECK=FAILED"
}

restore() {
  trap - EXIT INT TERM
  echo "== RESTORE ==" | tee -a "$LOG"
  systemctl --user start ai-comfyui 2>&1 | tee -a "$LOG"
  for i in $(seq 1 90); do curl -s -o /dev/null -m 2 http://127.0.0.1:8188/queue && break; sleep 2; done
  engine-switch iq3s 2>&1 | tee -a "$LOG"
  [ "$(ai-llm status 2>/dev/null | sed -n 's/^active profile: \([a-z0-9-]*\).*/\1/p' | head -1)" = iq3s ] || ai-llm iq3s 2>&1 | tee -a "$LOG"
  sudo systemctl start h3-studio.service 2>&1 | tee -a "$LOG"
  sleep 5
  d8b_check 2>&1 | tee "$EV/d8b_check_after_sudo_part.txt" | tee -a "$LOG"
}

if [ $DRY = 1 ]; then
  echo "== DRY RUN: nothing will be changed =="; pgrep -f m18_strata_sweep.py >/dev/null && echo "WARNING: strata sweep still running - wait for it before the real run"
  echo "current: $(ai-llm status 2>/dev/null | head -1)  h3-studio=$(systemctl is-active h3-studio.service) comfy=$(systemctl --user is-active ai-comfyui)"
  for s in "trap restore on EXIT/INT/TERM (start ai-comfyui, wait :8188, engine-switch iq3s, sudo start h3-studio, D8b check)" \
    "sudo systemctl stop h3-studio.service (ai-comfyui stays running)" "check :8188/queue is empty" \
    "engine-switch q6" "capture q6 launch flags (systemctl cat + /proc cmdline) -> q6_flags.txt; check -cms 0 -ctxcp 64 --reasoning-preserve" \
    "m18_engine_check_probe.py q6 q6.json --sizes 32768,65536,100000" "m18_budget_probe.py q6 budget_q6.json (thinking_budget_tokens=512 vs none, via :8082)" \
    "systemctl --user stop ai-comfyui" "ai-llm iq3s-max" "m18_engine_check_probe.py iq3s-max iq3s-max.json --sizes 65536,131072,200000" "restore"; do echo "DRY: $s"; done
  echo "sudo is only needed for h3-studio stop/start. Syntax check:"; bash -n "$0" && echo "bash -n OK"; exit 0
fi

pgrep -f m18_strata_sweep.py >/dev/null && { echo "strata sweep still running - abort"; exit 1; }
: > "$LOG"; trap restore EXIT INT TERM
echo "start $(date)" | tee -a "$LOG"
sudo -v || exit 1
run sudo systemctl stop h3-studio.service
q=$(curl -s -m 5 http://127.0.0.1:8188/queue); echo "ComfyUI queue: $q" | tee -a "$LOG"
echo "$q" | grep -q '"queue_running": \[\]' && echo "$q" | grep -q '"queue_pending": \[\]' || { echo "ComfyUI queue not empty/unreachable - abort"; exit 1; }
run engine-switch q6 || { echo "q6 switch failed"; exit 1; }
{ echo "# systemctl --user cat ai-llm-q6 (effective ExecStart)"; systemctl --user cat ai-llm-q6.service | grep -v '^#'
  echo; echo "# /proc cmdline"; tr '\0' ' ' < "/proc/$(systemctl --user show -p MainPID --value ai-llm-q6)/cmdline"; echo; } > "$EV/q6_flags.txt"
for f in -cms -ctxcp --reasoning-preserve; do grep -q -- "$f" "$EV/q6_flags.txt" && echo "FLAG $f: present" || echo "FLAG $f: ABSENT"; done | tee "$EV/q6_flags_check.txt"
python3 "$HERE/m18_engine_check_probe.py" q6 "$EV/q6.json" --sizes 32768,65536,100000 2>&1 | cut -c1-900 | tee "$EV/q6.log"
python3 "$HERE/m18_budget_probe.py" q6 "$EV/budget_q6.json" 2>&1 | cut -c1-900 | tee "$EV/budget_q6.log"
run systemctl --user stop ai-comfyui   # only now: ai-llm iq3s-max guard refuses while any ComfyUI process exists
run ai-llm iq3s-max || { echo "iq3s-max switch failed"; exit 1; }
python3 "$HERE/m18_engine_check_probe.py" iq3s-max "$EV/iq3s-max.json" --sizes 65536,131072,200000 2>&1 | cut -c1-900 | tee "$EV/iq3s-max.log"
echo "measurements done $(date)" | tee -a "$LOG"
