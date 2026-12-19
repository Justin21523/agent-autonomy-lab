#!/usr/bin/env bash
# M18-W2-02a rollback: restore gateway.py, daily_online profiles, CLI wrappers and omp mcp.json from the pre-change snapshot.
# The extra MCP_GW_TOKEN_*_ONLINE lines in ~/.config/mcp-gateway/env are harmless afterwards and are left in place.
# Usage: rollback_w2_02a_context7.sh [--dry-run]
set -euo pipefail
B=/mnt/c/ai_tools/hermes_bak_m18_w2_02a
DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1
(cd "$B" && sha256sum -c --quiet SHA256SUMS.txt)
put() { if [ $DRY = 1 ]; then echo "would restore $2"; else cp -p "$1" "$2"; echo "restored $2"; fi; }
put "$B/gateway/gateway.py" /mnt/c/ai_tools/mcp-gateway/gateway.py
for f in "$B"/profiles/*.json; do put "$f" "/mnt/c/ai_tools/mcp-gateway/profiles/$(basename "$f")"; done
for f in claude-local pi-local omp-local; do put "$B/cli/$f" "/mnt/c/ai_tools/ai-llm/$f"; done
put "$B/omp/mcp.json" /mnt/c/ai_tools/omp/agent/mcp.json
[ $DRY = 1 ] || systemctl --user restart mcp-gateway
echo "done (dry-run=$DRY)"
