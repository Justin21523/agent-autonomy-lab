#!/usr/bin/env bash
# M18-INFRA-FINAL: checkpoint/restore round trips on our OWN probe process only (never ComfyUI).
# usage: gpu-lease run --class BATCH --tag ckpt-probe -- bash scripts/m18_infra_ckpt_roundtrip.sh <out-dir>
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); OUT=$(realpath "$1"); BIN=$(mktemp -d)
NVCC=${NVCC:-/home/justin/miniconda3/envs/ai_env/bin/nvcc}
"$NVCC" -O2 -o "$BIN/ckpt_probe" "$ROOT/tests/cuda_checkpoint/ckpt_probe.cu" || exit 1
P=
cleanup() {
  if [ -n "$P" ] && kill -0 "$P" 2>/dev/null; then
    s=$(cuda-checkpoint --get-state --pid "$P" 2>/dev/null)
    case "$s" in *checkpointed*) cuda-checkpoint --action restore --pid "$P"; cuda-checkpoint --action unlock --pid "$P";;
                 *locked*) cuda-checkpoint --action unlock --pid "$P";; esac
    kill -TERM "$P"; for _ in $(seq 20); do kill -0 "$P" 2>/dev/null || break; sleep 0.5; done; kill -KILL "$P" 2>/dev/null
  fi
  rm -rf "$BIN"
}
trap cleanup EXIT
"$BIN/ckpt_probe" > "$OUT/ckpt_probe_heartbeat.log" 2>&1 & P=$!
beats() { grep -c '^BEAT' "$OUT/ckpt_probe_heartbeat.log"; }
wait_beats() { local want=$(( $(beats) + $1 )); for _ in $(seq 60); do [ "$(beats)" -ge "$want" ] && return 0; sleep 0.5; done; echo "heartbeat stalled"; return 1; }
snap() {
  local vram total
  vram=$(nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader | awk -F', ' -v p="$P" '$1==p{print $2}')
  total=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader)
  echo "[$1] state=$(cuda-checkpoint --get-state --pid $P) probe_vram=${vram:-none} gpu_used=$total $(awk '/^(VmRSS|VmSwap)/{printf "%s%s%s ",$1,$2,$3}' /proc/$P/status) beats=$(beats)"
}
step() { local t0 t1 rc; t0=$(date +%s.%N); cuda-checkpoint "$@" --pid "$P"; rc=$?; t1=$(date +%s.%N); echo "cuda-checkpoint $* rc=$rc secs=$(echo "$t1 - $t0" | bc)"; [ $rc = 0 ] || exit 1; }
for _ in $(seq 60); do grep -q '^READY' "$OUT/ckpt_probe_heartbeat.log" && break; sleep 0.5; done
head -1 "$OUT/ckpt_probe_heartbeat.log"
wait_beats 3 || exit 1
echo "== A: lock / checkpoint / restore / unlock"
snap before
step --action lock --timeout 10000; snap locked
step --action checkpoint; snap checkpointed
n=$(beats); sleep 3; echo "beats during checkpoint (3 s): $(( $(beats) - n ))"
step --action restore; snap restored_locked
step --action unlock; wait_beats 3 || exit 1; snap resumed
echo "== B: toggle x2, three rounds"
for r in 1 2 3; do
  step --toggle; snap "r$r off"; sleep 2
  step --toggle; wait_beats 2 || exit 1; snap "r$r on"
done
kill -TERM "$P"; wait "$P"; rc=$?; P=
tail -1 "$OUT/ckpt_probe_heartbeat.log"; echo "probe_exit=$rc"
echo "distinct_fnv=$(grep -o 'fnv=.*' "$OUT/ckpt_probe_heartbeat.log" | sort -u | wc -l) beats=$(beats) bad_beats=$(grep '^BEAT' "$OUT/ckpt_probe_heartbeat.log" | grep -vc 'gpu_bad=0 host_bad=0')"
exit $rc
