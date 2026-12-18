#!/usr/bin/env bash
# M18-D8b one-shot rollback: removes every drop-in / unit this ticket added, reloads systemd, restarts the
# affected services that are currently active, and checks that they come back `active`.
#
#   scripts/rollback_d8b.sh --dry-run          # print what would happen, change nothing
#   scripts/rollback_d8b.sh                    # roll back 8b-1 (--cache-none) and 8b-2 (ai.slice chain)
#   scripts/rollback_d8b.sh --only-8b2         # roll back only 8b-2, keep ComfyUI --cache-none
#
# Pre-D8b copies of every touched unit/drop-in: /mnt/c/ai_tools/d8b_slice_bak_20261218/ (SHA256SUMS inside).
# System drop-ins are removed via `sudo -n /usr/local/sbin/asudo` (agent sudo path); nothing else in /etc is touched.
set -uo pipefail

DRY=0; ONLY_8B2=0
for a in "$@"; do
  case "$a" in
    --dry-run) DRY=1 ;;
    --only-8b2) ONLY_8B2=1 ;;
    -h|--help) sed -n 2,11p "$0"; exit 0 ;;
    *) echo "unknown arg: $a" >&2; exit 2 ;;
  esac
done

U="$HOME/.config/systemd/user"
ASUDO=(sudo -n /usr/local/sbin/asudo)
run() { if [ $DRY = 1 ]; then echo "[dry-run] $*"; else echo "+ $*"; "$@"; fi; }

# ---- user-level files added by D8b -------------------------------------------------------------
USER_FILES=(
  "$U/ai.slice"
  "$U/ai-llm-iq3s.service.d/zz-d8b-slice.conf"
  "$U/ai-llm-iq3s-max.service.d/zz-d8b-slice.conf"
  "$U/ai-llm-q6.service.d/zz-d8b-slice.conf"
  "$U/ai-llm-fast.service.d/zz-d8b-slice.conf"
  "$U/ai-llm-fast-mx.service.d/zz-d8b-slice.conf"
  "$U/ai-llm-cydonia.service.d/zz-d8b-slice.conf"
  "$U/ai-comfyui.service.d/zz-d8b-slice.conf"
  "$U/ai-llm-sidecar.service.d/zz-d8b-slice.conf"
  "$U/mcp-gateway.service.d/zz-d8b-slice.conf"
)
[ $ONLY_8B2 = 0 ] && USER_FILES+=("$U/ai-comfyui.service.d/zz-d8b-cachenone.conf")

# ---- system-level drop-ins added by D8b (MemoryLow chain) --------------------------------------
SYS_FILES=(
  /etc/systemd/system/user.slice.d/zz-d8b-memorylow.conf
  /etc/systemd/system/user-1000.slice.d/zz-d8b-memorylow.conf
  /etc/systemd/system/user@1000.service.d/zz-d8b-memorylow.conf
)

user_changed=0; sys_changed=0
for f in "${USER_FILES[@]}"; do
  if [ -e "$f" ]; then run rm -f "$f"; user_changed=1; else echo "skip (absent): $f"; fi
done
# mcp-gateway.service.d did not exist before D8b: drop it if now empty
if [ -d "$U/mcp-gateway.service.d" ] && [ -z "$(ls -A "$U/mcp-gateway.service.d" 2>/dev/null | grep -v '^zz-d8b-slice.conf$')" ]; then
  run rmdir --ignore-fail-on-non-empty "$U/mcp-gateway.service.d"
fi
for f in "${SYS_FILES[@]}"; do
  if [ -e "$f" ]; then run "${ASUDO[@]}" rm -f "$f"; sys_changed=1; else echo "skip (absent): $f"; fi
  d=$(dirname "$f")
  if [ -d "$d" ] && [ -z "$(ls -A "$d" 2>/dev/null | grep -v '^zz-d8b-memorylow.conf$')" ]; then run "${ASUDO[@]}" rmdir --ignore-fail-on-non-empty "$d"; fi
done

[ $sys_changed = 1 ] && run "${ASUDO[@]}" systemctl daemon-reload
run systemctl --user daemon-reload

# ---- restart affected services that are active now (Slice= only changes on restart) ------------
SVCS=(ai-llm-sidecar mcp-gateway ai-comfyui)
for p in ai-llm-iq3s ai-llm-iq3s-max ai-llm-q6 ai-llm-fast ai-llm-fast-mx ai-llm-cydonia; do
  systemctl --user is-active --quiet "$p" && SVCS=("$p" "${SVCS[@]}")
done
for s in "${SVCS[@]}"; do run systemctl --user restart "$s"; done

if [ $DRY = 1 ]; then echo "[dry-run] would wait for: ${SVCS[*]} -> active"; exit 0; fi
rc=0
for s in "${SVCS[@]}"; do
  for i in $(seq 1 180); do systemctl --user is-active --quiet "$s" && break; sleep 5; done
  st=$(systemctl --user is-active "$s"); sl=$(systemctl --user show "$s" -p Slice --value)
  echo "$s: $st (slice=$sl)"; [ "$st" = active ] || rc=1
done
if [ $DRY = 0 ] && [ $ONLY_8B2 = 0 ]; then
  systemctl --user show ai-comfyui -p ExecStart --value | grep -q -- --cache-none && { echo "ERROR: --cache-none still present"; rc=1; }
fi
exit $rc
