#!/usr/bin/env bash
# Re-apply the M18-W1-02 post-change state after a rollback drill (from /mnt/c/ai_tools/harness_post_m18_w1_02).
set -euo pipefail
P=/mnt/c/ai_tools/harness_post_m18_w1_02
(cd "$P/files" && sha256sum -c ../SHA256SUMS --quiet) && echo "post snapshot OK"
(cd "$P/files" && find . -type f | sed 's#^\./#/#') | while read -r dst; do mkdir -p "$(dirname "$dst")"; cp -p "$P/files$dst" "$dst"; echo "  applied $dst"; done
chmod +x /mnt/c/ai_tools/ai-llm/pi-local /mnt/c/ai_tools/ai-llm/omp-local /mnt/c/ai_tools/opencode2/opencode2
while read -r l; do [ -e "$l" ] || ln -s "$HOME/.pi/agent/extensions" "$l"; done < "$P/ext_symlinks.txt"
systemctl --user restart opencode-server; sleep 2; systemctl --user is-active opencode-server
while read -r h f; do [ "$(sha256sum "/${f#./}" | cut -d' ' -f1)" = "$h" ] || { echo "MISMATCH $f"; exit 1; }; done < "$P/SHA256SUMS"
echo "REAPPLY CONSISTENT"
