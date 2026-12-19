#!/usr/bin/env bash
# M18-W2-01b one-command rollback: restore gateway.py, unit/drop-ins, CLI wrappers/MCP configs and the 3d-factory files
# from the snapshot, then restart mcp-gateway and health-check. New files added by W2-01b are left in place (unused).
#   scripts/rollback_w2_01b_bm25.sh --dry-run   # verify snapshot and print the plan; changes nothing
#   scripts/rollback_w2_01b_bm25.sh             # do it (run as justin, no sudo)
set -uo pipefail
BAK=/mnt/c/ai_tools/mcp_gw_bak_m18_w2_01b
DROPIN=$HOME/.config/systemd/user/mcp-gateway.service.d/zz-w2-01b-zerocloud.conf
DRY=0
case "${1:-}" in --dry-run) DRY=1 ;; "") ;; *) echo "usage: $0 [--dry-run]"; exit 2 ;; esac
fail() { echo "FAIL: $*"; exit 1; }

[ -f "$BAK/MANIFEST.txt" ] || fail "snapshot $BAK not found"
(cd "$BAK" && sha256sum -c --quiet SHA256SUMS.txt) || fail "snapshot checksum mismatch"
mapfile -t FILES < "$BAK/MANIFEST.txt"
echo "snapshot OK: $BAK (${#FILES[@]} files, sha256 verified)"

CHANGED=()
for f in "${FILES[@]}"; do cmp -s "$BAK/files$f" "$f" || CHANGED+=("$f"); done

if [ $DRY = 1 ]; then
  echo "== DRY RUN: nothing will be changed =="
  echo "1. save ${#CHANGED[@]} differing file(s) to ${BAK}_pre_rollback_<timestamp>/ and restore them:"
  for f in "${CHANGED[@]}"; do echo "     $f"; done
  [ -e "$DROPIN" ] && echo "2. remove added drop-in $DROPIN (saved first)" || echo "2. (added drop-in not present)"
  echo "3. systemctl --user daemon-reload && restart mcp-gateway"
  echo "4. health: unit active, :8770 on 127.0.0.1 only, Slice=ai.slice"
  echo "DRY_RUN=OK"
  exit 0
fi

SAVE=${BAK}_pre_rollback_$(date +%Y%m%d_%H%M%S)
for f in "${CHANGED[@]}"; do
  mkdir -p "$SAVE$(dirname "$f")" || fail "cannot create $SAVE"
  [ -e "$f" ] && { cp -p "$f" "$SAVE$f" || fail "save $f"; }
  cp -p "$BAK/files$f" "$f" || fail "restore $f"
done
if [ -e "$DROPIN" ]; then mkdir -p "$SAVE" && mv "$DROPIN" "$SAVE/" || fail "remove drop-in"; fi
systemctl --user daemon-reload && systemctl --user restart mcp-gateway || fail "restart failed"
for _ in $(seq 1 30); do [ -n "$(ss -ltnH 'sport = :8770')" ] && break; sleep 1; done
[ "$(systemctl --user is-active mcp-gateway)" = active ] || fail "unit not active"
[ "$(ss -ltnH 'sport = :8770' | awk '{print $4}')" = 127.0.0.1:8770 ] || fail ":8770 not listening on 127.0.0.1 only"
[ "$(systemctl --user show -p Slice --value mcp-gateway)" = ai.slice ] || fail "not in ai.slice"
echo "ROLLBACK=OK (previous state kept in $SAVE)"
