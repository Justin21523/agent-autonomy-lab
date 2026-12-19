#!/usr/bin/env python3
"""M18-W2-01b live test against the running :8770 gateway (no mocks): python3 tests/test_w2_01b_bm25_gateway.py -v
BM25 search transform: compressed listings, search_tools, and proof that call_tool cannot bypass SpokeBGuardMW, the
allow list or AuditMW. Only read-only or rejected-before-execution calls are made."""
import json, os, pathlib, sys, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.dont_write_bytecode = True
import m18_w2_01a_tools_baseline as gw  # noqa: E402

BEFORE = json.loads(pathlib.Path(ROOT, "reports", "evidence_w2_01a", "tools_before.json").read_text(encoding="utf-8"))
AUDIT_DIR = os.environ.get("MCP_GW_AUDIT_DIR", "/mnt/c/ai_projects/agent_audit")
COMPRESSED = ("web", "web-read", "desktop", "3d_create", "3d_factory")
SPOKEB = ("3d_create", "3d_game", "3d_world")


def call(ns, name, args):
    res = gw.rpc(ns, "tools/call", {"name": name, "arguments": args})
    return bool(res.get("isError")), " ".join(c.get("text", "") for c in res.get("content", []))


def via(ns, name, args):
    return call(ns, "call_tool", {"name": name, "arguments": args})


def audit_size():
    p = pathlib.Path(AUDIT_DIR, f"gateway_{time.strftime('%Y%m%d')}.jsonl")
    return p, (p.stat().st_size if p.exists() else 0)


def audit_since(mark):
    p, off = mark
    with open(p, "rb") as f:
        f.seek(off)
        return [json.loads(line) for line in f.read().decode().splitlines()]


class Listing(unittest.TestCase):
    def test_compressed_list_only_search_and_call(self):
        for ns in COMPRESSED:
            with self.subTest(ns=ns):
                tools = gw.list_tools(ns)
                self.assertEqual(sorted(t["name"] for t in tools), ["call_tool", "search_tools"])
                self.assertLessEqual(len(gw.dumps(tools)) / 4, 1100)

    def test_small_namespaces_unchanged(self):
        for ns in ("knowledge", "create", "game", "3d_game", "3d_world"):
            with self.subTest(ns=ns):
                self.assertEqual(sorted(t["name"] for t in gw.list_tools(ns)), BEFORE[ns]["names"])

    def test_every_hidden_tool_is_searchable(self):
        allow_web_read = set(BEFORE["web-read"]["names"])
        catalogs = {"web": BEFORE["web"]["names"], "web-read": sorted(allow_web_read), "desktop": BEFORE["desktop"]["names"],
                    "3d_create": BEFORE["3d_create"]["names"], "3d_factory": [n for ns in SPOKEB for n in BEFORE[ns]["names"]]}
        self.assertEqual(len(catalogs["3d_factory"]), 28)
        for ns, names in catalogs.items():
            for name in names:
                with self.subTest(ns=ns, name=name):
                    err, text = call(ns, "search_tools", {"query": name.replace("_", " ") + " " + name})
                    self.assertFalse(err, text)
                    self.assertIn(f"### {name}\n", text)

    def test_web_read_search_never_reveals_write_tools(self):
        for q in ("browser_click", "click type fill form drag upload evaluate"):
            _, text = call("web-read", "search_tools", {"query": q})
            found = {l[4:] for l in text.splitlines() if l.startswith("### ")}
            self.assertLessEqual(found, set(BEFORE["web-read"]["names"]))


class NoBypass(unittest.TestCase):
    """Every attack goes through call_tool; each must be refused AND written to the audit log."""
    ATTACKS = (("diagnose_asset", {"asset_dir": "/etc"}),
               ("agent_bridge_rpc", {"host": "evil.example", "port": 1, "method": "x", "params": {}}),
               ("build_terrain_and_pads", {"blueprint_path": "/etc/passwd"}),
               ("get_asset_job_status", {"job_id": "../../etc"}))

    def assert_denied(self, ns, name, args, marker, call_args=None):
        mark = audit_size()
        err, text = call(ns, "call_tool", call_args if call_args is not None else {"name": name, "arguments": args})
        self.assertTrue(err, text)
        self.assertIn(marker, text)
        recs = [r for r in audit_since(mark) if r["group"] == ns and r["client"] == "probe"]
        self.assertTrue(recs, "no audit record")
        self.assertFalse(any(r["ok"] for r in recs), recs)
        self.assertTrue(any(r.get("target") == name and r.get("denied") for r in recs), recs)

    def test_spoke_b_guard(self):
        for name, args in self.ATTACKS:
            owner = next(ns for ns in SPOKEB if name in BEFORE[ns]["names"])
            namespaces = ["3d_factory"] + (["3d_create"] if owner == "3d_create" else [])
            for ns in namespaces:
                with self.subTest(ns=ns, name=name):
                    self.assert_denied(ns, name, args, "denied by gateway")

    def test_spoke_b_guard_arguments_as_json_string(self):
        mark = audit_size()
        err, text = call("3d_factory", "call_tool", {"name": "diagnose_asset", "arguments": json.dumps({"asset_dir": "/etc"})})
        self.assertTrue(err, text)
        self.assertFalse(any(r["ok"] for r in audit_since(mark) if r["client"] == "probe"))

    def test_spoke_b_guard_direct_hidden_name(self):
        for ns in ("3d_factory", "3d_create"):
            err, text = call(ns, "diagnose_asset", {"asset_dir": "/etc"})
            self.assertTrue(err)
            self.assertIn("denied by gateway", text)

    def test_web_read_allow_list(self):
        for name in ("browser_click", "browser_evaluate", "browser_type"):
            with self.subTest(name=name):
                self.assert_denied("web-read", name, {"element": "x", "ref": "x"}, "not available in group web-read")

    def test_web_read_direct_hidden_name(self):
        err, text = call("web-read", "browser_click", {"element": "x", "ref": "x"})
        self.assertTrue(err)
        self.assertIn("not available in group web-read", text)

    def test_desktop_allow_list(self):
        self.assert_denied("desktop", "dbus_call", {}, "not available in group desktop")

    def test_synthetic_tools_cannot_recurse(self):
        err, _ = via("3d_factory", "call_tool", {"name": "diagnose_asset", "arguments": {"asset_dir": "/etc"}})
        self.assertTrue(err)


class Audited(unittest.TestCase):
    def test_allowed_call_through_call_tool_is_audited(self):
        mark = audit_size()
        err, text = via("3d_factory", "run_deterministic_gates",
                        {"baseline_snapshot": {"TIME_LIMIT_S": 90.0}, "current_constants": {"TIME_LIMIT_S": 90.0}})
        self.assertFalse(err, text)
        recs = [r for r in audit_since(mark) if r["client"] == "probe" and r["group"] == "3d_factory"]
        self.assertEqual(sorted(r["tool"] for r in recs), ["call_tool", "run_deterministic_gates"], recs)
        self.assertTrue(all(r["ok"] for r in recs))


if __name__ == "__main__":
    unittest.main()
