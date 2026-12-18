#!/usr/bin/env bash
# M18-D8a rollback: 580-open -> 595.112.07 (open, DKMS) using ONLY the offline pack, no network needed.
# PREPARED BY M18-D8a-PREP, NOT EXECUTED.  Offline order verified by apt-get -s against a synthesized
# post-switch dpkg status (see reports/M18-D8a-PREP_driver_migration_plan.md, section 5).
#
# usage:  sudo bash scripts/day8a_rollback_to_595_offline.sh [--dry-run] [--yes]
#
# What it does: verify pack checksums -> apt-mark unhold 580 set -> offline apt simulation -> offline install of the
# 16 595 driver packages (+ nvidia-firmware-595, + any supplementary package that went missing), which removes the 580
# set in the same transaction -> verify DKMS 595 for the boot kernel -> tell the user to reboot.  Never reboots.
set -euo pipefail
export LC_ALL=C DEBIAN_FRONTEND=noninteractive

DRY=0; YES=0
for a in "$@"; do case "$a" in --dry-run) DRY=1;; --yes) YES=1;; *) echo "unknown arg: $a"; exit 2;; esac; done

RB=/mnt/c/ai_tools/driver_rollback_595_112_07
VER595=595.112.07-0ubuntu0.26.04.1
MOD595=595.112.07
BOOT_KERNEL_EXPECTED=7.0.0-42-generic
LOG=/var/log/m18_d8a_rollback_$(date +%Y%m%d_%H%M%S).log
EMPTY_LISTS=$(mktemp -d /tmp/m18_d8a_lists.XXXXXX); mkdir -p "$EMPTY_LISTS/partial"
trap 'rm -rf "$EMPTY_LISTS"' EXIT
# Offline: apt sees only the installed packages + the local .deb files, so it can never download anything.
OFFLINE=(-o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts=/dev/null -o "Dir::State::Lists=$EMPTY_LISTS")

PKGS_580=(nvidia-driver-580-open nvidia-dkms-580-open nvidia-kernel-common-580 nvidia-kernel-source-580-open
          nvidia-firmware-580-580.196.07 libnvidia-compute-580 libnvidia-cfg1-580 libnvidia-common-580
          libnvidia-decode-580 libnvidia-encode-580 libnvidia-extra-580 libnvidia-fbc1-580 libnvidia-gl-580
          nvidia-compute-utils-580 nvidia-utils-580 xserver-xorg-video-nvidia-580)
CORE_595=(libnvidia-cfg1-595 libnvidia-common-595 libnvidia-compute-595 libnvidia-decode-595 libnvidia-encode-595
          libnvidia-extra-595 libnvidia-fbc1-595 libnvidia-gl-595 nvidia-compute-utils-595 nvidia-dkms-595-open
          nvidia-driver-590-open nvidia-driver-595-open nvidia-kernel-common-595 nvidia-kernel-source-595-open
          nvidia-utils-595 xserver-xorg-video-nvidia-595 nvidia-firmware-595-595.112.07)

die() { echo "ABORT: $*" >&2; exit 1; }
step() { echo; echo "=== $* ==="; }

[ "$(id -u)" = 0 ] || die "run with sudo"
[ "$DRY" = 1 ] || exec > >(tee -a "$LOG") 2>&1
echo "M18-D8a rollback to 595.112.07 (offline)   dry_run=$DRY   $(date --iso-8601=seconds)"

step "[1/7] pack integrity"
[ -f "$RB/SHA256SUMS" ] || die "missing $RB/SHA256SUMS"
(cd "$RB" && sha256sum -c --quiet SHA256SUMS) || die "checksum FAILED - pack is damaged"
echo "  OK: $(wc -l < "$RB/SHA256SUMS") files verified"

step "[2/7] collect .deb files"
debs=()
for p in "${CORE_595[@]}"; do
  f=$(ls "$RB"/apt/"${p}"_"${VER595}"_amd64.deb 2>/dev/null) || die "pack has no $p"
  debs+=("$f")
done
# supplementary packages (CUDA 12.4 toolkit, container toolkit, settings, ...): the switch does not touch them,
# so they are only (re)installed if they are no longer installed at the recorded version.
while IFS=$'\t' read -r src pkg arch ver size file; do
  [ "$src" = source ] && continue
  printf '%s\n' "${CORE_595[@]}" | grep -qx "$pkg" && continue
  cur=$(dpkg-query -W -f='${Status} ${Version}' "$pkg:$arch" 2>/dev/null || dpkg-query -W -f='${Status} ${Version}' "$pkg" 2>/dev/null || true)
  if [ "$cur" != "install ok installed $ver" ]; then echo "  supplementary missing/changed: $pkg ($cur) -> add $file"; debs+=("$RB/$file"); fi
done < "$RB/PACKAGES.tsv"
echo "  ${#debs[@]} .deb files selected"

step "[3/7] apt-mark unhold the 580 set"
held=(); for p in "${PKGS_580[@]}"; do apt-mark showhold | grep -qx "$p" && held+=("$p"); done
echo "  currently held: ${held[*]:-none}"
rm_args=(); for p in "${PKGS_580[@]}"; do dpkg -s "$p" >/dev/null 2>&1 && rm_args+=("$p-"); done
if [ "$DRY" = 1 ]; then echo "  (dry-run: would unhold ${#held[@]} packages)"
elif [ ${#held[@]} -gt 0 ]; then apt-mark unhold "${held[@]}"; fi

step "[4/7] offline simulation"
sim_hold=(); [ "$DRY" = 1 ] && sim_hold=(--ignore-hold)
apt-get -s "${OFFLINE[@]}" "${sim_hold[@]}" --no-install-recommends --allow-downgrades install "${debs[@]}" "${rm_args[@]}" \
  | grep -E '^(Inst|Remv) |newly|unmet|^E:' | tee /tmp/m18_d8a_rb_sim.txt
grep -qE 'unmet|^E:' /tmp/m18_d8a_rb_sim.txt && die "offline simulation failed"
grep -qE '^Remv (linux-|cuda-|nvidia-cuda|libcu|nvidia-container|nvidia-settings|nvidia-prime)' /tmp/m18_d8a_rb_sim.txt \
  && die "simulation removes packages outside the driver set"

if [ "$DRY" = 1 ]; then echo; echo "DRY-RUN finished, nothing changed."; exit 0; fi
if [ "$YES" != 1 ]; then
  read -r -p "Type YES to remove 580 and install 595.112.07 from the offline pack: " ans
  [ "$ans" = YES ] || die "not confirmed"
fi

step "[5/7] offline install (DKMS rebuilds 595 for every kernel with headers)"
apt-get "${OFFLINE[@]}" install -y --no-install-recommends --allow-downgrades "${debs[@]}" "${rm_args[@]}"

step "[6/7] verify"
dkms status | grep -E '^nvidia/' | sed 's/^/  /'
dkms status -m nvidia -v "$MOD595" -k "$BOOT_KERNEL_EXPECTED" | grep -q installed \
  || die "DKMS nvidia/$MOD595 NOT installed for $BOOT_KERNEL_EXPECTED - DO NOT REBOOT, inspect $LOG"
mv=$(modinfo -k "$BOOT_KERNEL_EXPECTED" -F version nvidia 2>/dev/null || true)
[ "$mv" = "$MOD595" ] || die "boot-kernel nvidia module is '$mv', expected $MOD595 - DO NOT REBOOT"
echo "  boot kernel $BOOT_KERNEL_EXPECTED nvidia module = $mv"
for p in nvidia-driver-595-open nvidia-dkms-595-open libnvidia-compute-595; do
  [ "$(dpkg-query -W -f='${Version}' "$p")" = "$VER595" ] || die "$p not at $VER595"
done
for p in "${PKGS_580[@]}"; do dpkg -s "$p" 2>/dev/null | grep -q '^Status: install ok installed' && echo "  NOTE: $p still installed"; done
echo "  595.112.07 driver set installed"

step "[7/7] done - NOT rebooting"
cat <<EOF
  Review the output above (log: $LOG).  Then reboot manually:   sudo reboot
  After reboot:  nvidia-smi --query-gpu=driver_version,power.limit --format=csv   -> 595.112.07, 300.00 W
EOF
