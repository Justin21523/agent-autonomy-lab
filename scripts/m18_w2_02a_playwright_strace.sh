#!/usr/bin/env bash
# M18-W2-02a: open a local test page with the exam Chromium flags under strace -f; any non-loopback connect or DNS query fails.
#   scripts/m18_w2_02a_playwright_strace.sh [output-dir]
set -uo pipefail
ROOT=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
OUT=${1:-$ROOT/reports/evidence_w2_02a}; mkdir -p "$OUT"
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/open_page.py" <<'PY'
import functools, http.server, json, pathlib, sys, tempfile, threading
sys.path.insert(0, "/mnt/c/ai_projects/3d-factory")
sys.dont_write_bytecode = True
from playwright.sync_api import sync_playwright
from src.world_factory.world_qc_runner import _browser_launch_spec
d = tempfile.mkdtemp()
pathlib.Path(d, "index.html").write_text('<!doctype html><a href="http://127.0.0.1:9/x" ping="http://example.com/p">x</a><canvas id=c></canvas>'
                                         '<script>window.ok=!!document.getElementById("c").getContext("webgl2")</script>')
class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Q, directory=d))
threading.Thread(target=srv.serve_forever, daemon=True).start()
exe, args = _browser_launch_spec()
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, executable_path=exe, args=["--no-sandbox", *args])
    page = b.new_page(); page.goto(f"http://127.0.0.1:{srv.server_address[1]}/index.html", wait_until="networkidle")
    ok = page.evaluate("window.ok")
    page.wait_for_timeout(30000)          # leave room for delayed background requests
    b.close()
srv.shutdown()
print(json.dumps({"webgl2": ok, "args": args}))
PY
cd "$TMP" && CUDA_VISIBLE_DEVICES="" PYTHONDONTWRITEBYTECODE=1 strace -f -yy -s 256 -e trace=connect,sendto,sendmsg,sendmmsg,execve -o "$TMP/trace" \
  python3 "$TMP/open_page.py" | tee "$OUT/playwright_page.json"
RC=${PIPESTATUS[0]}
python3 /mnt/c/ai_projects/3d-factory/scripts/net_tree_audit.py "$TMP/trace" > "$OUT/playwright_net_audit.json"; NET=$?
cat "$OUT/playwright_net_audit.json"
echo "PLAYWRIGHT_STRACE=$([ $RC = 0 ] && [ $NET = 0 ] && echo PASS || echo FAIL) (page rc=$RC, audit rc=$NET)"
[ $RC = 0 ] && [ $NET = 0 ]
