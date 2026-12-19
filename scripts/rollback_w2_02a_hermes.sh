#!/usr/bin/env bash
# M18-W2-02a rollback: put the pre-upgrade ~/.hermes (v0.23.6, code + venvs + state DBs) and its user units back.
# The current ~/.hermes is renamed aside, never deleted. Messages/sessions created after the backup stay only in that copy.
# Usage: rollback_w2_02a_hermes.sh [--dry-run] [--backup <dir>]
set -euo pipefail
DRY=0; B=""
while [ $# -gt 0 ]; do case "$1" in --dry-run) DRY=1 ;; --backup) B=$2; shift ;; *) echo "unknown: $1" >&2; exit 2 ;; esac; shift; done
[ -n "$B" ] || B=$(ls -d "$HOME"/.hermes.bak_w2_02a_* 2>/dev/null | tail -1)
[ -d "$B/hermes" ] && [ -s "$B/SHA256SUMS.txt" ] || { echo "no usable backup at '$B'" >&2; exit 1; }
echo "backup: $B"
(cd "$B" && sha256sum -c --quiet SHA256SUMS.txt) && echo "checksums OK"
run() { if [ $DRY = 1 ]; then echo "would run: $*"; else "$@"; fi; }
TS=$(date +%Y%m%d_%H%M%S)
run systemctl --user stop hermes-gateway.service tool-factory-bot.service openclaw-relay.path openclaw-relay.timer ws-watch.timer
run /mnt/c/ai_tools/mcp-gateway/reload-clients
run mv "$HOME/.hermes" "$HOME/.hermes.failed_w2_02a_$TS"
run cp -a "$B/hermes" "$HOME/.hermes"
run cp -a "$B/outside/systemd/." "$HOME/.config/systemd/user/"
run cp -a "$B/outside/bin/." "$HOME/.local/bin/"
run systemctl --user daemon-reload
run systemctl --user start hermes-gateway.service tool-factory-bot.service openclaw-relay.path openclaw-relay.timer ws-watch.timer
echo "rollback done (dry-run=$DRY)"
