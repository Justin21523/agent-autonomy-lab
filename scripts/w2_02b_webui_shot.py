#!/usr/bin/env python3
"""W2-02b: headless 1080p shot of the OpenClaw Control UI without any credential; report console errors."""
import json, re, sys
from playwright.sync_api import sync_playwright

out = sys.argv[1]
msgs, errors = [], []
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-background-networking", "--no-proxy-server", "--disable-component-update"])
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    pg.on("console", lambda m: msgs.append(f"{m.type}: {m.text}"))
    pg.on("pageerror", lambda e: errors.append(str(e)))
    r = pg.goto("http://127.0.0.1:18789/", wait_until="load", timeout=20000)
    pg.wait_for_timeout(5000)
    pg.screenshot(path=out)
    text = pg.inner_text("body")
    url = pg.url
    b.close()
res = {"http": r.status, "url_has_token": bool(re.search(r"token=", url)), "text_has_long_secret": bool(re.search(r"\b[A-Fa-f0-9]{32,}\b", text)),
       "page_errors": errors, "console_errors": [m for m in msgs if m.startswith("error")], "console_warnings": [m for m in msgs if m.startswith("warning")][:5],
       "visible_text": text[:600]}
print(json.dumps(res, ensure_ascii=False, indent=1))
