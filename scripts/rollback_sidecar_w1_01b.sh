#!/usr/bin/env bash
# M18-W1-01b rollback: restore the :8082 sidecar code from the pre-hotfix snapshot, restart, verify.
#
#   scripts/rollback_sidecar_w1_01b.sh --dry-run   # verify the snapshot and print what would change; touches nothing
#   scripts/rollback_sidecar_w1_01b.sh             # restore + restart ai-llm-sidecar.service + health check (no sudo)
#
# Only the files listed in the snapshot's SHA256SUMS.txt are restored; logs/ and .git/ are never touched.
# Note: rolling back re-introduces the `fast` HTTP 400 that W1-01b fixes.
set -euo pipefail
B=/mnt/c/ai_tools/ai-llm/sidecar.bak_m18_w1_01b
D=/mnt/c/ai_tools/ai-llm/sidecar
DRY=0
case "${1:-}" in
  "") ;;
  --dry-run) DRY=1 ;;
  *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
esac
[ -f "$B/SHA256SUMS.txt" ] || { echo "snapshot missing: $B"; exit 2; }
(cd "$B" && sha256sum -c SHA256SUMS.txt --quiet) && echo "snapshot integrity OK ($(wc -l < "$B/SHA256SUMS.txt") files)"

n=0
while read -r _ rel; do
  rel=${rel#./}
  cmp -s "$B/$rel" "$D/$rel" && continue
  n=$((n + 1))
  if [ $DRY = 1 ]; then echo "[dry-run] would restore $D/$rel"; else mkdir -p "$(dirname "$D/$rel")"; cp -p "$B/$rel" "$D/$rel"; echo "restored $D/$rel"; fi
done < "$B/SHA256SUMS.txt"
echo "files differing from snapshot: $n"

if [ $DRY = 1 ]; then echo "[dry-run] would run: systemctl --user restart ai-llm-sidecar.service, then check :8082 health and :8083"; exit 0; fi
systemctl --user restart ai-llm-sidecar.service
for _ in $(seq 1 30); do curl -sf -m 2 http://127.0.0.1:8082/__sidecar/health >/dev/null && break; sleep 0.5; done
curl -sf -m 3 http://127.0.0.1:8082/__sidecar/health >/dev/null && curl -sf -m 3 http://127.0.0.1:8083/api/alerts >/dev/null || { echo "ROLLBACK FAILED: sidecar unhealthy"; exit 1; }
(cd "$D" && sha256sum -c "$B/SHA256SUMS.txt" --quiet) && echo "ROLLBACK CONSISTENT"
