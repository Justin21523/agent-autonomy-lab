#!/usr/bin/env bash
# M18-INFRA-FINAL: zram0 8G -> 16G via zram-generator, applied live (no reboot).  Only zram0 is touched; /swap.img is not.
# usage: m18_infra_zram_16g.sh --dry-run            (no root)
#        sudo bash m18_infra_zram_16g.sh            apply
#        sudo bash m18_infra_zram_16g.sh --rollback [--dry-run]
set -euo pipefail
CONF=/etc/systemd/zram-generator.conf
BAK=/mnt/c/ai_tools/infra_final_bak_20261219
UNIT=systemd-zram-setup@zram0.service
DRY=0; MODE=apply
for a in "$@"; do case "$a" in --dry-run) DRY=1;; --rollback) MODE=rollback;; *) echo "unknown option $a" >&2; exit 2;; esac; done

(cd "$BAK" && sha256sum --quiet -c SHA256SUMS.txt) || { echo "snapshot damaged: $BAK" >&2; exit 1; }
new=$(mktemp); trap 'rm -f "$new"' EXIT
if [ "$MODE" = rollback ]; then cat "$BAK/zram-generator.conf" > "$new"
else sed -E 's/^zram-size = .*/zram-size = 16384/' "$CONF" > "$new"; fi
want=$(sed -n 's/^zram-size = //p' "$new")
have=$(( $(cat /sys/block/zram0/disksize) / 1048576 ))
used=$(awk '$1=="/dev/zram0"{print int($4/1024)}' /proc/swaps); used=${used:-0}
avail=$(awk '/^MemAvailable/{print int($2/1024)}' /proc/meminfo)
echo "mode=$MODE dry_run=$DRY size_now=${have}MiB size_new=${want}MiB zram_used=${used}MiB mem_available=${avail}MiB"
diff -u "$CONF" "$new" || true
# swapoff pulls every swapped page back: need the used amount plus 8 GiB headroom.
[ "$avail" -gt $(( used + 8192 )) ] || { echo "refused: MemAvailable too low for swapoff" >&2; exit 3; }
if [ "$have" = "$want" ] && cmp -s "$CONF" "$new"; then echo "already ${want}MiB, nothing to do"; exit 0; fi
if [ "$DRY" = 1 ]; then
  echo "would: install new $CONF; daemon-reload; swapoff /dev/zram0; restart $UNIT; start dev-zram0.swap; verify ${want}MiB"; exit 0
fi
[ "$(id -u)" = 0 ] || { echo "need root" >&2; exit 4; }
old=$(mktemp); cp "$CONF" "$old"
restore() {
  trap - ERR
  echo "FAILED: restoring previous config" >&2
  install -m644 "$old" "$CONF"; systemctl daemon-reload
  # always rebuild the device so its size matches the restored config
  systemctl stop dev-zram0.swap || true
  systemctl restart "$UNIT"; systemctl start dev-zram0.swap
  rm -f "$old" "$new"
  echo "restored: zram0=$(( $(cat /sys/block/zram0/disksize) / 1048576 ))MiB" >&2
  exit 5
}
trap restore ERR
install -m644 "$new" "$CONF"
systemctl daemon-reload
systemctl stop dev-zram0.swap
if grep -q '^/dev/zram0[[:space:]]' /proc/swaps; then false; fi
systemctl restart "$UNIT"
systemctl start dev-zram0.swap
got=$(( $(cat /sys/block/zram0/disksize) / 1048576 ))
[ "$got" = "$want" ]
grep -Eq '^/dev/zram0[[:space:]].*[[:space:]]100$' /proc/swaps
grep -q '\[zstd\]' /sys/block/zram0/comp_algorithm
trap 'rm -f "$new"' EXIT; trap - ERR; rm -f "$old"
echo "OK zram0=${got}MiB"; zramctl; swapon --show; free -h
