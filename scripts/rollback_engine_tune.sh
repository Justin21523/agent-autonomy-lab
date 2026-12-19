#!/usr/bin/env bash
# M18-ENGINE-TUNE one-shot rollback (stage 1 + stage 2).  No sudo.
#
#   scripts/rollback_engine_tune.sh --dry-run   # verify the snapshot and list what would change; touches nothing
#   scripts/rollback_engine_tune.sh             # restore, daemon-reload, restart the LLM unit only if it is one we changed
#
# Restores: engine-switch, ai-llm-fast.service (num_speculative_tokens / cgroup-parent), q6 and iq3s-max unit +
# drop-ins from the snapshot; removes iq3s-max zz-tune-memguard.conf.  iq3s / ai.slice / ComfyUI are never touched.
set -euo pipefail
B=/mnt/c/ai_tools/engine_tune_bak_20261219
U=$HOME/.config/systemd/user
DRY=0
case "${1:-}" in "") ;; --dry-run) DRY=1 ;; *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;; esac
(cd $B && sha256sum -c SHA256SUMS --quiet) && echo "snapshot integrity OK"
changed=()
restore() {  # <snapshot file> <destination>
  [ -f "$1" ] || return 0
  cmp -s "$1" "$2" && return 0
  changed+=("$2")
  if [ $DRY = 1 ]; then echo "[dry-run] would restore $2"; else cp "$1" "$2"; echo "restored $2"; fi
}
restore $B/engine-switch /mnt/c/ai_tools/ai-launcher/engine-switch
for f in $B/units/*.service $B/units/*.service.d/*.conf; do restore "$f" "$U/${f#$B/units/}"; done
T=$U/ai-llm-iq3s-max.service.d/zz-tune-memguard.conf
if [ -e "$T" ]; then changed+=("$T"); if [ $DRY = 1 ]; then echo "[dry-run] would remove $T"; else rm -f "$T"; echo "removed $T"; fi; fi
echo "items differing from snapshot: ${#changed[@]}"
[ ${#changed[@]} -eq 0 ] && exit 0
if [ $DRY = 1 ]; then echo "[dry-run] would run: systemctl --user daemon-reload; restart an affected LLM profile if it is the active one"; exit 0; fi
systemctl --user daemon-reload
cur=$(ai-llm status 2>/dev/null | sed -n 's/^active profile: \([a-z0-9-]*\).*/\1/p' | head -1)
for c in "${changed[@]}"; do
  case "$c" in *ai-llm-"$cur".service*) ai-llm stop; ai-llm "$cur"; break ;; esac
done
echo "rollback done; active profile: $(ai-llm status 2>/dev/null | head -1)"
