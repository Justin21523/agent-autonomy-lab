#!/bin/bash
# W2-02b rollback: OpenClaw program + state (incl. DB) back to the pre-upgrade backup.
#   --dry-run       check archives and hashes, print the plan (changes nothing)     [default]
#   --restore-test  extract everything into a temp dir, compare every file hash, delete the temp dir
#   --apply         stop gateway, swap program dir and state dir back (current ones are kept aside), start gateway
set -euo pipefail
B=/mnt/c/ai_tools/openclaw_bak_m18_w2_02b
S=$HOME/.hermes/backup_m18_w2_02b_secrets
A="sudo -n /usr/local/sbin/asudo"
APP=/mnt/c/ai_tools/agent/openclaw
W=/mnt/c/ai_projects/agent_work
check() { (cd "$B" && sha256sum -c --quiet SHA256SUMS.txt) && (cd "$S" && sha256sum -c --quiet SHA256SUMS.txt); }
case "${1:---dry-run}" in
  --dry-run)
    check; echo "archives OK; backup version $(cat "$B/openclaw_version.txt"), live $(jq -r .version "$APP/app/node_modules/openclaw/package.json")"
    echo "apply would: stop openclaw-gateway; mv $APP/{app,node} and $W/openclaw aside (*.rollback_<ts>); extract program.tar.zst and openclaw_work.tar.zst; replay ACL; start"
    echo "system files (units, nft, sandbox) are in $B/system.tar.zst and are restored by hand only" ;;
  --restore-test)
    check
    T=$(mktemp -d /mnt/c/ai_tools/w2_02b_restore_test.XXXXXX); chmod 700 "$T"; trap 'rm -rf -- "$T"' EXIT
    mkdir "$T"/{program,system,work,oc2}
    zstd -dc "$B/program.tar.zst" | tar -C "$T/program" -xf - &
    zstd -dc "$B/system.tar.zst" | tar -C "$T/system" -xf - &
    zstd -dc "$S/openclaw_work.tar.zst" | tar -C "$T/work" -xf - --no-same-owner --no-same-permissions &
    zstd -dc "$S/opencode2_config.tar.zst" | tar -C "$T/oc2" -xf - &
    wait; chmod -R u+rX "$T"
    bad=0
    for pair in "program:$B/program.files.sha256" "system:$B/system.files.sha256" "work:$S/openclaw_work.files.sha256" "oc2:$S/opencode2_config.files.sha256"; do
      d=${pair%%:*}; m=${pair#*:}; n=$(wc -l < "$m")
      f=$( (cd "$T/$d" && sha256sum -c "$m" 2>/dev/null) | grep -vc ': OK$' || true)
      echo "restore-test $d: $n files, $f mismatches"; bad=$((bad + f))
    done
    [ "$bad" = 0 ] && echo "RESTORE_TEST=PASS (0 mismatches)" || { echo "RESTORE_TEST=FAIL ($bad)"; exit 1; } ;;
  --apply)
    check; ts=$(date +%Y%m%d_%H%M%S)
    sudo -n /usr/bin/systemctl stop openclaw-gateway.service
    $A -- mv "$APP/app" "$APP/app.rollback_$ts"; $A -- mv "$APP/node" "$APP/node.rollback_$ts"
    zstd -dc "$B/program.tar.zst" | $A -- tar -C "$APP" --same-owner -xf -
    $A -- chown -R agent:agent "$APP/app" "$APP/node"
    $A -- mv "$W/openclaw" "$W/openclaw.rollback_$ts"
    zstd -dc "$S/openclaw_work.tar.zst" | $A -- tar -C "$W" --numeric-owner --same-owner -xf -
    $A -- setfacl --restore="$S/openclaw_work.acl"
    sudo -n /usr/bin/systemctl start openclaw-gateway.service
    echo "rolled back to $(cat "$B/openclaw_version.txt"); previous trees kept as *.rollback_$ts" ;;
  *) sed -n 2,6p "$0"; exit 2 ;;
esac
