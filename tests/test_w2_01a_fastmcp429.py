#!/usr/bin/env python3
"""M18-W2-01a live test against the running :8770 gateway (no mocks): python3 tests/test_w2_01a_fastmcp429.py -v
421 Host/Origin guard, Bearer auth, tools/list equal to the pre-upgrade baseline, tools/call through the gateway
middleware, and the system red lines. Only read-only or rejected-before-execution tool calls are made."""
import json, os, pathlib, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.dont_write_bytecode = True
import m18_w2_01a_tools_baseline as gw  # noqa: E402

BEFORE = json.loads(pathlib.Path(ROOT, "reports", "evidence_w2_01a", "tools_before.json").read_text(encoding="utf-8"))
LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
P = gw.PORT


def status(headers=None, auth=True, ns="3d_game"):
    return gw.request(f"/mcp/{ns}", LIST, headers=headers, auth=auth)[0]


def call(ns, name, args):
    return gw.rpc(ns, "tools/call", {"name": name, "arguments": args})


def text(res):
    return " ".join(c.get("text", "") for c in res.get("content", []))


def run(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()


class HostOrigin(unittest.TestCase):
    def test_forged_host_421(self):
        for h in ("evil.example", f"evil.example:{P}", f"127.0.0.1.evil.example:{P}", "127.0.0.1", "localhost",
                  "127.0.0.1:9999", "localhost:8771", f"[::1]:{P}", f"0.0.0.0:{P}", ""):
            with self.subTest(host=h):
                self.assertEqual(status({"Host": h}), 421)

    def test_forged_origin_421(self):
        for o in ("https://evil.example", "http://evil.example", f"http://evil.example:{P}", "null",
                  "http://127.0.0.1:9999", "http://localhost", f"https://127.0.0.1:{P}"):
            with self.subTest(origin=o):
                self.assertEqual(status({"Origin": o}), 421)

    def test_421_comes_before_auth(self):
        self.assertEqual(status({"Host": "evil.example"}, auth=False), 421)
        self.assertEqual(status({"Origin": "https://evil.example"}, auth=False), 421)

    def test_legit_host_and_origin_200(self):
        for h in (f"127.0.0.1:{P}", f"localhost:{P}", f"LocalHost:{P}"):
            for o in (None, f"http://127.0.0.1:{P}", f"http://localhost:{P}"):
                with self.subTest(host=h, origin=o):
                    self.assertEqual(status({"Host": h, **({"Origin": o} if o else {})}), 200)


class Auth(unittest.TestCase):
    def test_no_token_401(self):
        for ns in gw.NAMESPACES + ["real"]:
            with self.subTest(ns=ns):
                self.assertEqual(status(auth=False, ns=ns), 401)

    def test_bad_token_401(self):
        self.assertEqual(status({"Authorization": "Bearer nope"}, auth=False), 401)

    def test_real_desktop_still_gated(self):
        self.assertEqual(status(ns="real"), 403)   # probe client has no enable ticket


class Regression(unittest.TestCase):
    def test_tools_equal_baseline(self):
        for ns in gw.NAMESPACES:
            with self.subTest(ns=ns):
                if ns in ("web", "web-read", "desktop", "3d_create"):   # M18-W2-01b: listed through BM25 search
                    self.assertEqual(sorted(t["name"] for t in gw.list_tools(ns)), ["call_tool", "search_tools"])
                    continue
                self.assertEqual([gw.model_view(t) for t in sorted(gw.list_tools(ns), key=lambda t: t["name"])],
                                 [gw.model_view(t) for t in BEFORE[ns]["tools"]])

    def test_call_spoke_b_through_gateway(self):
        res = call("3d_game", "run_deterministic_gates", {"baseline_snapshot": {"TIME_LIMIT_S": 90.0},
                                                          "current_constants": {"TIME_LIMIT_S": 90.0}})
        self.assertFalse(res.get("isError"), text(res))
        res = call("3d_create", "get_asset_job_status", {"job_id": "w2_01a_nonexistent"})
        self.assertNotIn("denied by gateway", text(res))
        self.assertTrue(res.get("content"))

    def test_spoke_b_guard_still_denies(self):
        for ns, name, args in (("3d_create", "diagnose_asset", {"asset_dir": "/etc"}),
                               ("3d_game", "agent_bridge_rpc", {"host": "evil.example", "port": 1, "method": "x", "params": {}}),
                               ("3d_world", "build_terrain_and_pads", {"blueprint_path": "/etc/passwd"})):
            with self.subTest(ns=ns):
                res = call(ns, name, args)
                self.assertTrue(res.get("isError"))
                self.assertIn("denied by gateway", text(res))

    def test_allow_filter_still_denies(self):
        res = call("web-read", "browser_click", {"element": "x", "ref": "x"})
        self.assertTrue(res.get("isError"))
        self.assertIn("not available in group web-read", text(res))


class RedLines(unittest.TestCase):
    def test_versions(self):
        venv = "/mnt/c/ai_tools/mcp-gateway/venv/bin/python"
        out = run(venv, "-c", "import importlib.metadata as m;print(m.version('fastmcp'),m.version('fastmcp-tasks'),m.version('certifi'))")
        fm, tasks, certifi = out.split()
        self.assertEqual((fm, tasks), ("4.2.9", "4.2.9"))
        self.assertGreaterEqual(tuple(map(int, certifi.split("."))), (2026, 10, 19))

    def test_listen_loopback_only(self):
        lines = run("ss", "-ltnH", f"sport = :{P}").splitlines()
        self.assertEqual([l.split()[3] for l in lines], [f"127.0.0.1:{P}"])

    def test_cgroup(self):
        show = dict(l.split("=", 1) for l in run("systemctl", "--user", "show", "mcp-gateway", "-p",
                                                  "ActiveState,MainPID,Slice,OOMScoreAdjust,CPUWeight").splitlines())
        self.assertEqual((show["ActiveState"], show["Slice"], show["OOMScoreAdjust"], show["CPUWeight"]),
                         ("active", "ai.slice", "300", "50"))
        self.assertIn("/ai.slice/mcp-gateway.service", pathlib.Path(f"/proc/{show['MainPID']}/cgroup").read_text())
        self.assertEqual(pathlib.Path(f"/proc/{show['MainPID']}/oom_score_adj").read_text().strip(), "300")


if __name__ == "__main__":
    unittest.main()
