#!/bin/bash
# W2-02b: nft counters before -> probe inside the OpenClaw sandbox (same uid/gid as the gateway) -> counters after.
set -uo pipefail
R=$(cd "$(dirname "$0")/.." && pwd); EV=$R/reports/evidence_w2_02b; TAG=${1:-before}
A="sudo -n /usr/local/sbin/asudo"
$A -- nft list table inet agent_guard > "$EV/nft_${TAG}_pre_probe.txt"
$A -- systemd-run --quiet --pipe --wait --collect --slice=agent.slice --uid=agent --gid=openclaw -p SupplementaryGroups=agent -p UMask=0027 -p RuntimeMaxSec=90 -- \
    /usr/local/libexec/openclaw-sandbox --run /usr/bin/python3 -I - < "$R/scripts/w2_02b_sandbox_probe.py" | tee "$EV/sandbox_probe_${TAG}.jsonl"
rc=${PIPESTATUS[0]}
$A -- nft list table inet agent_guard > "$EV/nft_${TAG}_post_probe.txt"
diff "$EV/nft_${TAG}_pre_probe.txt" "$EV/nft_${TAG}_post_probe.txt"
echo "probe rc=$rc"
