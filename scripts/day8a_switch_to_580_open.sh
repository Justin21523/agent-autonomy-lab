#!/usr/bin/env bash
# M18-D8a: switch NVIDIA driver 595.112.07 (open, DKMS) -> nvidia-driver-580-open 580.196.07 (open, DKMS).
# PREPARED BY M18-D8a-PREP, NOT EXECUTED.  Review reports/M18-D8a-PREP_driver_migration_plan.md first.
#
# usage:  sudo bash scripts/day8a_switch_to_580_open.sh [--dry-run] [--yes]
#   --dry-run  only run every check and the apt simulation, change nothing
#   --yes      skip the interactive "type YES" confirmation
#
# Design decisions (from the PREP inventory, 2026-12-18):
#  * Kernel modules come from DKMS (nvidia-dkms-580-open), exactly like the current 595 setup.
#    Prebuilt linux-modules-nvidia-580-open-<kver> are NOT used: for the pinned boot kernel 7.0.0-42 (and 43)
#    they require nvidia-kernel-common-580 = 580.178.04, which is no longer in the archive (only 580.196.07 / 580.142),
#    so they cannot be installed together with the 580.196.07 userspace.  44/48 prebuilt would match, but mixing
#    prebuilt + DKMS is avoided.  Secure Boot is disabled, so unsigned DKMS modules load.
#  * --no-install-recommends: the 595 install had no i386 libs / recommends; keeps the same footprint.
#  * The 16 packages that apt removes are named explicitly (pkg-) so nothing is removed by surprise.
#  * After install, all 16 580 packages are apt-mark hold (unattended-upgrades honours holds).
#  * The script NEVER reboots and NEVER touches GRUB.
set -euo pipefail
export LC_ALL=C DEBIAN_FRONTEND=noninteractive

DRY=0; YES=0
for a in "$@"; do case "$a" in --dry-run) DRY=1;; --yes) YES=1;; *) echo "unknown arg: $a"; exit 2;; esac; done

RB=/mnt/c/ai_tools/driver_rollback_595_112_07
TARGET_VER=580.196.07-0ubuntu0.26.04.1
TARGET_MOD=580.196.07
BOOT_KERNEL_EXPECTED=7.0.0-42-generic
LOG=/var/log/m18_d8a_switch_$(date +%Y%m%d_%H%M%S).log

PKGS_580=(nvidia-driver-580-open nvidia-dkms-580-open nvidia-kernel-common-580 nvidia-kernel-source-580-open
          nvidia-firmware-580-580.196.07 libnvidia-compute-580 libnvidia-cfg1-580 libnvidia-common-580
          libnvidia-decode-580 libnvidia-encode-580 libnvidia-extra-580 libnvidia-fbc1-580 libnvidia-gl-580
          nvidia-compute-utils-580 nvidia-utils-580 xserver-xorg-video-nvidia-580)
REMOVE_595=(nvidia-driver-595-open nvidia-driver-590-open nvidia-dkms-595-open nvidia-kernel-common-595
            nvidia-kernel-source-595-open libnvidia-compute-595 libnvidia-cfg1-595 libnvidia-common-595
            libnvidia-decode-595 libnvidia-encode-595 libnvidia-extra-595 libnvidia-fbc1-595 libnvidia-gl-595
            nvidia-compute-utils-595 nvidia-utils-595 xserver-xorg-video-nvidia-595)

die() { echo "ABORT: $*" >&2; exit 1; }
step() { echo; echo "=== $* ==="; }

[ "$(id -u)" = 0 ] || die "run with sudo"
[ "$DRY" = 1 ] || exec > >(tee -a "$LOG") 2>&1
echo "M18-D8a switch to 580-open   dry_run=$DRY   $(date --iso-8601=seconds)"

step "[1/8] rollback pack integrity ($RB/SHA256SUMS)"
[ -f "$RB/SHA256SUMS" ] || die "missing $RB/SHA256SUMS - rollback pack not available, refusing to continue"
n=$(wc -l < "$RB/SHA256SUMS"); [ "$n" -ge 68 ] || die "SHA256SUMS has $n entries, expected 68"
(cd "$RB" && sha256sum -c --quiet SHA256SUMS) || die "rollback pack checksum FAILED"
echo "  OK: $n files verified"

step "[2/8] kernels / boot target"
echo "  running kernel: $(uname -r)"
pin=$(grep -h '^GRUB_DEFAULT' /etc/default/grub /etc/default/grub.d/*.cfg 2>/dev/null | tail -1)
echo "  effective $pin"
echo "$pin" | grep -q "gnulinux-$BOOT_KERNEL_EXPECTED-advanced" \
  || die "GRUB default is not pinned to $BOOT_KERNEL_EXPECTED any more - re-run PREP inventory"
grep -q "set default=\"gnulinux-advanced-.*>gnulinux-$BOOT_KERNEL_EXPECTED-advanced" /boot/grub/grub.cfg \
  || die "/boot/grub/grub.cfg default does not point at $BOOT_KERNEL_EXPECTED"
KERNELS=$(dpkg -l 'linux-image-[0-9]*-generic' | awk '/^ii/{sub("linux-image-","",$2); print $2}')
for k in $KERNELS; do
  [ -e "/lib/modules/$k/build" ] && h=headers_ok || h=NO_HEADERS
  echo "  installed kernel $k : $h"
done
[ -e "/lib/modules/$BOOT_KERNEL_EXPECTED/build" ] || die "no headers for boot kernel $BOOT_KERNEL_EXPECTED - DKMS cannot build"
command -v mokutil >/dev/null && echo "  $(mokutil --sb-state 2>&1)"

step "[3/8] GPU users (switching libs under running CUDA processes breaks them until reboot)"
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader 2>/dev/null | sed 's/^/  /' || true
echo "  (recommended: stop ComfyUI / 3d jobs before continuing; this script does not stop services)"

step "[4/8] apt simulation"
rm_args=(); for p in "${REMOVE_595[@]}"; do dpkg -s "$p" >/dev/null 2>&1 && rm_args+=("$p-"); done
apt-get -s install --no-install-recommends "nvidia-driver-580-open=$TARGET_VER" "${rm_args[@]}" | grep -E '^(Inst|Remv) |newly' | tee /tmp/m18_d8a_sim.txt
grep -qE '^Remv (linux-|cuda-|nvidia-cuda|libcu|nvidia-container|nvidia-settings|nvidia-prime)' /tmp/m18_d8a_sim.txt \
  && die "simulation removes packages outside the 595 driver set - inspect /tmp/m18_d8a_sim.txt"
inst=$(grep -c '^Inst ' /tmp/m18_d8a_sim.txt || true); remv=$(grep -c '^Remv ' /tmp/m18_d8a_sim.txt || true)
echo "  simulation: install=$inst remove=$remv (PREP expected 16 / 16)"

if [ "$DRY" = 1 ]; then echo; echo "DRY-RUN finished, nothing changed."; exit 0; fi
if [ "$YES" != 1 ]; then
  read -r -p "Type YES to install nvidia-driver-580-open and remove the 595 set: " ans
  [ "$ans" = YES ] || die "not confirmed"
fi

step "[5/8] install 580-open (DKMS builds for every kernel with headers; takes several minutes)"
apt-get install -y --no-install-recommends "nvidia-driver-580-open=$TARGET_VER" "${rm_args[@]}"

step "[6/8] verify modules for the boot kernel"
dkms status | grep -E '^nvidia/' | sed 's/^/  /'
dkms status -m nvidia -v "$TARGET_MOD" -k "$BOOT_KERNEL_EXPECTED" | grep -q installed \
  || die "DKMS nvidia/$TARGET_MOD NOT installed for $BOOT_KERNEL_EXPECTED - DO NOT REBOOT; run scripts/day8a_rollback_to_595_offline.sh"
mv=$(modinfo -k "$BOOT_KERNEL_EXPECTED" -F version nvidia 2>/dev/null || true)
echo "  modinfo nvidia ($BOOT_KERNEL_EXPECTED) version = $mv"
[ "$mv" = "$TARGET_MOD" ] || die "boot-kernel nvidia module is '$mv', expected $TARGET_MOD - DO NOT REBOOT"
if command -v lsinitramfs >/dev/null; then
  lsinitramfs "/boot/initrd.img-$BOOT_KERNEL_EXPECTED" | grep -q 'nvidia' \
    && echo "  initramfs contains nvidia modules (check they were regenerated: $(stat -c %y /boot/initrd.img-$BOOT_KERNEL_EXPECTED))" \
    || echo "  initramfs has no nvidia modules (normal: loaded from rootfs)"
fi
for p in "${REMOVE_595[@]}"; do dpkg -s "$p" 2>/dev/null | grep -q '^Status: install ok installed' && die "$p still installed"; done
echo "  595 driver set removed"

step "[7/8] apt-mark hold the 580 set (blocks unattended-upgrades from pulling 595 back)"
apt-mark hold "${PKGS_580[@]}"
apt-mark showhold | sed 's/^/  held: /'
held=$(apt-mark showhold | grep -cE -- '-580|580-open' || true)
[ "$held" -ge 16 ] || die "only $held 580 packages held"

step "[8/8] done - NOT rebooting"
cat <<EOF
  Review the output above (log: $LOG).
  When satisfied, reboot manually:     sudo reboot
  After reboot verify:
    nvidia-smi --query-gpu=driver_version,power.limit --format=csv   -> 580.196.07, 300.00 W
    systemctl status ai-power-profile.service                       -> active (exited), sets RTX 5080 300 W
    nvidia-smi | grep 'CUDA Version'                                 -> 13.0
  If anything is wrong:   sudo bash scripts/day8a_rollback_to_595_offline.sh
EOF
