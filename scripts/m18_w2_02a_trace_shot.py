#!/usr/bin/env python3
"""M18-W2-02a: 1080p screenshot of the :8083 trace page for one session, with a console-error check. Usage: <sid> <out.png>"""
import json, sys
sys.dont_write_bytecode = True
from playwright.sync_api import sync_playwright

sid, out = sys.argv[1], sys.argv[2]
errors = []
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-background-networking", "--no-proxy-server", "--disable-component-update",
                                               "--no-pings", "--disable-domain-reliability", "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"])
    page = b.new_page(viewport={"width": 1920, "height": 1080}, color_scheme="dark")
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto("http://127.0.0.1:8083", wait_until="domcontentloaded")
    page.wait_for_timeout(2000)
    page.evaluate("sid => select(sid)", sid)
    page.wait_for_timeout(2000)
    # show the tool calls rather than the long first prompt
    page.evaluate("() => { const t = document.querySelectorAll('details'); t.forEach(d => { if (/think|search_tools|call_tool/i.test(d.textContent)) d.open = true; }); }")
    info = page.evaluate("() => ({details: document.querySelectorAll('details').length, open: document.querySelectorAll('details[open]').length,"
                         " overflow_x: document.documentElement.scrollWidth > innerWidth, title: document.querySelector('#ttl').textContent})")
    page.screenshot(path=out)
    b.close()
print(json.dumps({**info, "console_errors": errors}, ensure_ascii=False))
