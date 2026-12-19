#!/usr/bin/env bash
# M18-W2-01c rollback: restore gateway/CLI configs from the pre-change snapshot, move the files this work order added aside,
# restart mcp-gateway. Installed tool dirs (serena, codebase-memory, context7) are left in place: nothing loads them after rollback.
#   rollback_w2_01c_oss_mcp.sh [--dry-run]
set -euo pipefail
B=/mnt/c/ai_tools/mcp_gw_bak_m18_w2_01c
DRY=0; case "${1:-}" in --dry-run) DRY=1 ;; "") ;; *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;; esac
(cd "$B" && sha256sum -c --quiet SHA256SUMS.txt) || { echo "ERROR: snapshot checksum mismatch, nothing changed" >&2; exit 1; }
G=/mnt/c/ai_tools/mcp-gateway
ADDED=(
  "$G/oss_mcp.py"
  "$G/profiles/claude-local.daily_online.json" "$G/profiles/claude-local.coding_offline.json"
  "$G/profiles/pi-local.daily_online.json" "$G/profiles/pi-local.coding_offline.json"
  "$HOME/.config/systemd/user/ai-coding.slice"
  "$HOME/.local/bin/brave-cdp" "$HOME/.local/bin/code-project"
  "$G/code-project" "$G/empty" "$G/brave-cdp"
)
run() { if [ "$DRY" = 1 ]; then echo "  would: $*"; else "$@"; fi; }
echo "== restore snapshot files (only those that differ)"
n=0
while IFS= read -r src; do
  dst=${src#"$B/files"}
  if ! cmp -s "$src" "$dst"; then run cp -a "$src" "$dst"; n=$((n+1)); fi
done < <(find "$B/files" -type f | sort)
echo "  $n file(s) differ"
echo "== move added files aside"
TRASH="$B/removed_$(date +%Y%m%d_%H%M%S)"
for f in "${ADDED[@]}"; do
  [ -e "$f" ] || [ -L "$f" ] || continue
  run mkdir -p "$TRASH"; run mv "$f" "$TRASH/$(basename "$f")"
done
echo "== restart mcp-gateway"
run systemctl --user daemon-reload
run systemctl --user restart mcp-gateway
[ "$DRY" = 1 ] && echo "DRY RUN: nothing changed" || { sleep 3; echo "mcp-gateway: $(systemctl --user is-active mcp-gateway)"; }
