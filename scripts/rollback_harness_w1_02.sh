#!/usr/bin/env bash
# M18-W1-02 rollback: restore harness files from the immutable snapshot, remove everything this work order added, verify.
# usage: rollback_harness_w1_02.sh [--no-restart]    (needs no sudo; restarts user unit opencode-server unless --no-restart)
set -euo pipefail
B=/mnt/c/ai_tools/harness_bak_m18_w1_02
[ -d "$B/files" ] || { echo "snapshot missing: $B"; exit 2; }
echo "[1/5] verify snapshot integrity"; (cd "$B/files" && sha256sum -c ../SHA256SUMS --quiet) && echo "  snapshot OK"
echo "[2/5] restore files from snapshot (excluding pi/opencode binaries, which were not modified)"
restore() { # rel path under files/ -> absolute path
  local rel="$1" dst="/${1#./}"; dst="/${dst#/}"
  mkdir -p "$(dirname "$dst")"; cp -p --no-preserve=mode "$B/files/$rel" "$dst.tmp.$$" && mv -f "$dst.tmp.$$" "$dst"; echo "  restored $dst"
}
(cd "$B/files" && find . -type f | grep -vE '/\.local/bin/(pi|opencode)$' | sed 's#^\./##') | while read -r rel; do restore "$rel"; done
chmod +x /mnt/c/ai_tools/ai-llm/pi-local /mnt/c/ai_tools/ai-llm/omp-local /mnt/c/ai_tools/opencode2/opencode2 2>/dev/null || true
echo "[3/5] remove additions of this work order"
rm -f  ~/.pi/agent/extensions/bounded-convergence.ts ~/.pi/agent/keep-head-compaction.json
rmdir  ~/.pi/agent/extensions 2>/dev/null || true
rm -rf ~/.pi/agent/bounded-convergence ~/.config/pi-linehash-edit
for d in /mnt/c/ai_tools/agent-state/pi-local/* /mnt/c/ai_tools/agent-state/pi-local/.lanes/*/*; do
  [ -L "$d/extensions" ] && rm -f "$d/extensions" && echo "  removed symlink $d/extensions"
done 2>/dev/null || true
echo "[4/5] restart opencode-server"
if [ "${1:-}" != "--no-restart" ]; then systemctl --user restart opencode-server && sleep 2 && systemctl --user is-active opencode-server; fi
echo "[5/5] verify rollback consistency"
(cd "$B/files" && sha256sum -c ../SHA256SUMS --quiet) ; rc=0
while read -r h f; do dst="/${f#./}"; [ "$(sha256sum "$dst" | cut -d' ' -f1)" = "$h" ] || { echo "  MISMATCH $dst"; rc=1; }; done < <(grep -vE '/\.local/bin/(pi|opencode)$' "$B/SHA256SUMS")
for p in ~/.pi/agent/extensions/bounded-convergence.ts ~/.pi/agent/keep-head-compaction.json; do [ ! -e "$p" ] || { echo "  LEFTOVER $p"; rc=1; }; done
[ "$(pi --version 2>&1 | tail -1)" = "1.5.2" ] || { echo "  pi version != 1.5.2"; rc=1; }
[ $rc = 0 ] && echo "ROLLBACK CONSISTENT" || echo "ROLLBACK INCONSISTENT"; exit $rc
