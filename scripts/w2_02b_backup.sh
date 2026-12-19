#!/bin/bash
# W2-02b: consistent backup of OpenClaw (gateway stopped) + opencode2 config. Secrets go to a 0700 dir, never to git/Downloads.
set -euo pipefail
B=/mnt/c/ai_tools/openclaw_bak_m18_w2_02b
S=$HOME/.hermes/backup_m18_w2_02b_secrets
A="sudo -n /usr/local/sbin/asudo"
[ -e "$B/SHA256SUMS.txt" ] && { echo "backup already exists: $B (not overwriting)"; exit 1; }
umask 077; mkdir -p "$B" "$S"; chmod 755 "$B"; chmod 700 "$S"
sudo -n /usr/bin/systemctl stop openclaw-gateway.service
trap 'sudo -n /usr/bin/systemctl start openclaw-gateway.service' EXIT
APP=/mnt/c/ai_tools/agent/openclaw
# program (no secrets)
(cd "$APP" && find app node -type f -print0 | xargs -0 sha256sum) > "$B/program.files.sha256" &
tar -C "$APP" -cf - app node | zstd -q -T0 -3 > "$B/program.tar.zst"; wait
# system files (no secrets)
SYS=(usr/local/libexec/openclaw-sandbox usr/local/libexec/openclaw-isolation-check usr/local/libexec/openclaw-audit usr/local/libexec/openclaw-plugins
     usr/local/libexec/agent-netguard-lan6 etc/systemd/system/openclaw-gateway.service etc/systemd/system/openclaw-audit.service
     etc/systemd/system/agent-netguard.service etc/nftables.d/agent-guard.nft mnt/c/ai_tools/agent/openclaw-safe-update
     mnt/c/ai_tools/agent/openclaw-task mnt/c/ai_tools/agent/openclaw-relay home/justin/.config/systemd/user/openclaw-relay.path
     home/justin/.config/systemd/user/openclaw-relay.service home/justin/.local/bin/opencode2 mnt/c/ai_tools/opencode2/opencode2
     mnt/c/ai_tools/opencode2/code-run-opencode2)
tar -C / -cf - "${SYS[@]}" | zstd -q -T0 -3 > "$B/system.tar.zst"
(cd / && find "${SYS[@]}" -type f -print0 | xargs -0 sha256sum) > "$B/system.files.sha256"
# secrets: whole OpenClaw work tree (state DB, config, tokens), env file, opencode2 config
W=/mnt/c/ai_projects/agent_work
$A -- tar -C "$W" --numeric-owner --no-xattrs --no-acls -cf - openclaw | zstd -q -T0 -3 > "$S/openclaw_work.tar.zst"
$A -c "cd $W && find openclaw -type f -print0 | xargs -0 sha256sum" > "$S/openclaw_work.files.sha256"
$A -- getfacl -R -p -n "$W/openclaw" > "$S/openclaw_work.acl"
$A -- cat /mnt/c/ai_tools/agent/secrets/openclaw.env > "$S/openclaw.env"
tar -C /mnt/c/ai_tools -cf - opencode2/config | zstd -q -T0 -3 > "$S/opencode2_config.tar.zst"
(cd /mnt/c/ai_tools && find opencode2/config -type f -print0 | xargs -0 sha256sum) > "$S/opencode2_config.files.sha256"
cat "$APP/app/node_modules/openclaw/package.json" | jq -r .version > "$B/openclaw_version.txt"
chmod 600 "$S"/*; chmod 644 "$B"/*
(cd "$B" && sha256sum program.tar.zst system.tar.zst *.files.sha256 openclaw_version.txt > SHA256SUMS.txt)
(cd "$S" && sha256sum openclaw_work.tar.zst openclaw.env opencode2_config.tar.zst *.files.sha256 openclaw_work.acl > SHA256SUMS.txt && chmod 600 SHA256SUMS.txt)
du -sh "$B" "$S"
