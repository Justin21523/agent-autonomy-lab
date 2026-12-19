#!/usr/bin/env bash
# M18-W2-01a one-command rollback: gateway.py + requirements.lock.txt + venv (FastMCP 4.2.7) from the snapshot,
# then restart mcp-gateway and health-check. Offline (copies the snapshotted venv, no pip).
#   scripts/rollback_w2_01a_fastmcp.sh --dry-run   # verify snapshot and print the plan; changes nothing
#   scripts/rollback_w2_01a_fastmcp.sh             # do it (run as justin, no sudo)
set -uo pipefail
GW=/mnt/c/ai_tools/mcp-gateway
BAK=/mnt/c/ai_tools/mcp_gw_bak_m18_w2_01a
ROOT=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
PROBE=$ROOT/scripts/m18_w2_01a_tools_baseline.py
BEFORE=$ROOT/reports/evidence_w2_01a/tools_before.json
FILES=(gateway.py requirements.lock.txt)
DRY=0
case "${1:-}" in --dry-run) DRY=1 ;; "") ;; *) echo "usage: $0 [--dry-run]"; exit 2 ;; esac

ver() { local d; d=$(ls -d "$1"/lib/python*/site-packages/fastmcp-*.dist-info 2>/dev/null | head -1); d=${d##*/fastmcp-}; echo "${d%.dist-info}"; }
fail() { echo "FAIL: $*"; exit 1; }

[ -d "$BAK/tree" ] || fail "snapshot $BAK/tree not found"
(cd "$BAK" && sha256sum -c --quiet SHA256SUMS.txt) || fail "snapshot checksum mismatch"
[ "$(ver "$BAK/tree/venv")" = 4.2.7 ] || fail "snapshot venv is not fastmcp 4.2.7 (got '$(ver "$BAK/tree/venv")')"
[ -f "$BEFORE" ] && [ -f "$PROBE" ] || fail "baseline or probe missing"
echo "snapshot OK: $BAK (sha256 verified, venv fastmcp $(ver "$BAK/tree/venv"))"
echo "current venv fastmcp: $(ver "$GW/venv")"

if [ $DRY = 1 ]; then
  echo "== DRY RUN: nothing will be changed =="
  echo "1. systemctl --user stop mcp-gateway"
  echo "2. move current venv and ${FILES[*]} to ${BAK}_pre_rollback_<timestamp>/"
  for f in "${FILES[@]}"; do
    cmp -s "$BAK/tree/$f" "$GW/$f" && s=unchanged || s=DIFFERS
    echo "3. restore $f from snapshot ($s now)"
  done
  echo "3. restore venv/ from snapshot"
  echo "4. systemctl --user start mcp-gateway"
  echo "5. health: unit active, :8770 on 127.0.0.1 only, Slice=ai.slice, venv 4.2.7, tools/list equals $BEFORE"
  echo "DRY_RUN=OK"
  exit 0
fi

SAVE=${BAK}_pre_rollback_$(date +%Y%m%d_%H%M%S)
mkdir -p "$SAVE" || fail "cannot create $SAVE"
systemctl --user stop mcp-gateway || fail "stop failed"
mv "$GW/venv" "$SAVE/venv" || fail "cannot move venv"
for f in "${FILES[@]}"; do cp -a "$GW/$f" "$SAVE/$f" && cp -a "$BAK/tree/$f" "$GW/$f" || fail "restore $f"; done
cp -a "$BAK/tree/venv" "$GW/venv" || fail "restore venv"
systemctl --user start mcp-gateway || fail "start failed"
for _ in $(seq 1 30); do [ -n "$(ss -ltnH 'sport = :8770')" ] && break; sleep 1; done

[ "$(systemctl --user is-active mcp-gateway)" = active ] || fail "unit not active"
[ "$(ss -ltnH 'sport = :8770' | awk '{print $4}')" = 127.0.0.1:8770 ] || fail ":8770 not listening on 127.0.0.1 only"
[ "$(systemctl --user show -p Slice --value mcp-gateway)" = ai.slice ] || fail "not in ai.slice"
[ "$(ver "$GW/venv")" = 4.2.7 ] || fail "venv version wrong"
python3 "$PROBE" --out "$SAVE/tools_after_rollback.json" --compare "$BEFORE" || fail "tools/list differs from baseline"
echo "ROLLBACK=OK (previous state kept in $SAVE)"
