#!/usr/bin/env python3
"""M18-W2-01c live tests against the running :8770 gateway and the real sandboxed servers (no mocks).

  /mnt/c/ai_tools/mcp-gateway/venv/bin/python tests/test_w2_01c_oss_mcp.py -v
The idle-exit test waits for Serena's TTL (180 s + reaper period), so the file takes about 4 minutes."""
import asyncio, glob, json, os, pathlib, shutil, subprocess, sys, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.dont_write_bytecode = True
import m18_w2_01a_tools_baseline as gw  # noqa: E402
from fastmcp import Client  # noqa: E402
from fastmcp.client.transports import StdioTransport  # noqa: E402

GW_DIR = "/mnt/c/ai_tools/mcp-gateway"
SLICE_CG = f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/ai.slice/ai-coding.slice"
CANARY_DIR = "/mnt/c/ai_projects/agent_work/w2_01c_canary_project"
CANARY = "CANARYSECRET7Q3X"


def gw_token(name):
    for line in pathlib.Path(gw.ENV_FILE).read_text().splitlines():
        if line.startswith(f"MCP_GW_TOKEN_{name}="):
            return line.split("=", 1)[1].strip().strip('"')
    raise KeyError(f"MCP_GW_TOKEN_{name}")


ORDINARY_TOKENS = ("PROBE", "CLAUDE_LOCAL", "PI_LOCAL", "OMP_LOCAL", "HERMES_LOCAL", "OPENCODE")


def post(ns, method, params=None, profile="daily_online", headers=None):
    h = dict(headers or {})
    if profile:
        h["X-MCP-Profile"] = profile
    if ns == "docs_online" and "Authorization" not in h:          # M18-W2-02a: only ONLINE tokens reach this namespace
        h["Authorization"] = "Bearer " + gw_token("PROBE_ONLINE")
    return gw.request(f"/mcp/{ns}", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, headers=h)


def rpc(ns, method, params=None, profile="daily_online"):
    status, text = post(ns, method, params, profile)
    if status != 200:
        raise RuntimeError(f"{ns} {method}: HTTP {status} {text[:200]}")
    data = [l[5:].strip() for l in text.splitlines() if l.startswith("data:")]
    msg = json.loads(data[-1] if data else text)
    if "error" in msg:
        raise RuntimeError(f"{ns} {method}: {msg['error']}")
    return msg["result"]


def call(ns, name, args, profile="daily_online"):
    res = rpc(ns, "tools/call", {"name": name, "arguments": args}, profile)
    return bool(res.get("isError")), " ".join(c.get("text", "") for c in res.get("content", []))


def via(ns, name, args):
    return call(ns, "call_tool", {"name": name, "arguments": args})


def scopes(kind):
    return glob.glob(f"{SLICE_CG}/mcp-{kind}-*.scope")


def scope_pids(kind):
    return [int(p) for s in scopes(kind) for p in pathlib.Path(s, "cgroup.procs").read_text().split()]


def gateway_pids(pattern):
    out = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split()
    return [int(p) for p in out]


class A_ProfileIsolation(unittest.TestCase):
    """Runs first: before anything has started a gated backend."""

    def test_gate_refuses_and_starts_nothing(self):
        before = len(gateway_pids("context7-mcp/dist/index.js"))
        for ns, profile in (("docs_online", None), ("docs_online", "coding_offline"), ("docs_online", "3d_factory"),
                            ("docs_online", "coding"), ("serena", None), ("serena", "3d_factory"), ("codebase", "interactive"),
                            ("serena", "${MCP_PROFILE}")):
            with self.subTest(ns=ns, profile=profile):
                self.assertEqual(post(ns, "tools/list", profile=profile)[0], 403)
        self.assertEqual(len(gateway_pids("context7-mcp/dist/index.js")), before)

    def test_ordinary_token_with_forged_header_is_403(self):
        """M18-W2-02a: header spoofing. No ordinary/exam token reaches Context7, nothing starts, the refusal is audited."""
        before = len(gateway_pids("context7-mcp/dist/index.js"))
        t0 = time.time()
        for name in ORDINARY_TOKENS:
            auth = {"Authorization": "Bearer " + gw_token(name)}
            for method in ("tools/list", "tools/call"):
                with self.subTest(token=name, method=method):
                    status, _ = post("docs_online", method, {"name": "resolve-library-id", "arguments": {"libraryName": "react"}},
                                     "daily_online", auth)
                    self.assertEqual(status, 403)
        self.assertEqual(len(gateway_pids("context7-mcp/dist/index.js")), before)
        log = f"/mnt/c/ai_projects/agent_audit/gateway_{time.strftime('%Y%m%d')}.jsonl"
        denied = {r["client"] for r in map(json.loads, open(log)) if r["ts"] >= t0 - 1 and r["tool"] == "_token_gate"}
        self.assertEqual(denied, {n.lower().replace("_", "-") for n in ORDINARY_TOKENS})

    def test_online_token_still_needs_the_profile_header(self):
        self.assertEqual(post("docs_online", "tools/list", profile=None)[0], 403)

    def test_only_daily_online_lists_context7(self):
        for f in glob.glob(f"{GW_DIR}/profiles/*.json"):
            with self.subTest(file=os.path.basename(f)):
                has = "docs_online" in pathlib.Path(f).read_text()
                self.assertEqual(has, f.endswith(".daily_online.json"))
        for f in (os.path.expanduser("~/.config/opencode/opencode.json"), "/mnt/c/ai_tools/opencode2/config/opencode.json"):
            self.assertNotIn("docs_online", pathlib.Path(f).read_text())
        # Hermes keeps MCP connections in a long-lived gateway (env fixed at its start), so it gets none of the three.
        for f in ("/mnt/c/ai_tools/ai-llm/hermes-local", os.path.expanduser("~/.hermes/profiles/ailocal/config.yaml")):
            for word in ("docs_online", "/mcp/serena", "/mcp/codebase"):
                self.assertNotIn(word, pathlib.Path(f).read_text(), f)
        for f in ("/mnt/c/ai_tools/ai-llm/omp-local",):
            lines = [l for l in pathlib.Path(f).read_text().splitlines() if "docs_online" in l]
            self.assertEqual(len(lines), 1, f)
            self.assertTrue(lines[0].strip().startswith("daily_online)"), lines[0])

    def test_421_and_loopback_only(self):
        for headers in ({"Host": "evil.example:8770"}, {"Origin": "http://evil.example"}):
            self.assertEqual(post("serena", "tools/list", headers=headers)[0], 421)
        lines = [l.split()[3] for l in subprocess.run(["ss", "-ltnH"], capture_output=True, text=True).stdout.splitlines()]
        ours = [a for a in lines if a.rsplit(":", 1)[1] in ("8770", "8783", "8931", "9222", "9749")]
        self.assertEqual(ours, ["127.0.0.1:8770"])


class B_Serena(unittest.TestCase):
    def test_1_compressed_and_small(self):
        tools = rpc("serena", "tools/list")["tools"]
        self.assertEqual(sorted(t["name"] for t in tools), ["call_tool", "search_tools"])
        self.assertLessEqual(len(gw.dumps(tools)) / 4, 2500)

    def test_2_symbol_queries(self):
        err, text = via("serena", "get_symbols_overview", {"relative_path": "tests/test_engine_switch_guard.py"})
        self.assertFalse(err, text)
        self.assertIn("Guard", text)
        err, text = via("serena", "find_symbol", {"name_path_pattern": "jl", "relative_path": "scripts/d8b_stress_30m.py"})
        self.assertFalse(err, text)
        self.assertIn('"Function"', text)

    def test_3_in_ai_coding_slice_without_network(self):
        pids = scope_pids("serena")
        self.assertTrue(pids, "no serena scope under ai.slice/ai-coding.slice")
        cmds = {p: pathlib.Path(f"/proc/{p}/cmdline").read_bytes().replace(b"\0", b" ").decode() for p in pids}
        lsp = [p for p, c in cmds.items() if "pyright-langserver" in c]
        self.assertTrue(lsp, cmds)
        ifaces = [l.split(":")[0].strip() for l in pathlib.Path(f"/proc/{lsp[0]}/net/dev").read_text().splitlines()[2:]]
        self.assertEqual(ifaces, ["lo"])
        self.assertEqual(int(pathlib.Path(SLICE_CG, "memory.max").read_text()), 8 * 2**30)
        self.assertEqual(int(pathlib.Path(SLICE_CG, "memory.high").read_text()), 6 * 2**30)

    def test_4_allow_list(self):
        for name in ("delete_memory", "write_memory", "safe_delete_symbol", "execute_shell_command"):
            err, text = via("serena", name, {})
            self.assertTrue(err, f"{name}: {text}")


class C_Codebase(unittest.TestCase):
    def test_index_and_search_through_gateway(self):
        err, text = via("codebase", "index_repository", {"repo_path": ROOT, "mode": "fast"})
        self.assertFalse(err, text)
        err, text = via("codebase", "list_projects", {"format": "json"})
        self.assertFalse(err, text)
        name = next(p["name"] for p in json.loads(text)["projects"] if p.get("root_path", ROOT) == ROOT)
        err, text = via("codebase", "search_graph", {"project": name, "name_pattern": "^HostOriginASGI$|^d8b_check$|^Guard$"})
        self.assertFalse(err, text)
        self.assertIn("Guard", text)

    def test_outside_project_and_write_tools_refused(self):
        err, text = via("codebase", "index_repository", {"repo_path": "/mnt/c/ai_tools/mcp-gateway"})
        self.assertTrue(err or "error" in text.lower(), text)
        err, text = via("codebase", "delete_project", {"project": "x"})
        self.assertTrue(err, text)

    def test_secrets_never_indexed(self):
        """Negative test on a throwaway project, through the same launcher (stdio), so the real index gets no canary."""
        shutil.rmtree(CANARY_DIR, ignore_errors=True)
        os.makedirs(f"{CANARY_DIR}/secrets_dir")
        files = {".env": f"API_KEY={CANARY}1\n", "server.env": f"X={CANARY}2\n", "prod.env": f"Y={CANARY}3\n", ".env.local": f"Z={CANARY}4\n",
                 "my_secret.py": f"def hidden_secret_fn():\n    return '{CANARY}5'\n", "api_token.json": f'{{"v": "{CANARY}6"}}\n',
                 "secrets_dir/inner.py": f"def hidden_dir_fn():\n    return '{CANARY}7'\n",
                 "app.py": "def visible_symbol():\n    return 1\n"}
        for rel, body in files.items():
            pathlib.Path(CANARY_DIR, rel).write_text(body)

        async def run():
            env = {k: os.environ[k] for k in ("HOME", "PATH", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if k in os.environ}
            env["MCP_OSS_PROJECT"] = CANARY_DIR
            out = {}
            for kind in ("codebase", "serena"):
                transport = StdioTransport("/usr/bin/python3", [f"{GW_DIR}/oss_mcp.py", kind, "canary"], env=env)
                async with Client(transport) as c:
                    async def t(name, args):
                        r = await c.call_tool(name, args, raise_on_error=False)
                        return " ".join(getattr(x, "text", "") for x in r.content)
                    if kind == "codebase":
                        out["index"] = await t("index_repository", {"repo_path": CANARY_DIR, "mode": "fast", "name": "w2canary"})
                        out["code"] = await t("search_code", {"project": "w2canary", "pattern": CANARY, "format": "json"})
                        out["graph"] = await t("search_graph", {"project": "w2canary", "name_pattern": "^(hidden_secret_fn|hidden_dir_fn|visible_symbol)$"})
                        dbs = [p for p in glob.glob("/mnt/c/ai_tools/codebase-memory/index/**/*w2canary*", recursive=True) if os.path.isfile(p)]
                        out["db_files"] = len(dbs)
                        out["db_leak"] = any(CANARY.encode() in pathlib.Path(p).read_bytes() for p in dbs)
                        await t("delete_project", {"project": "w2canary"})
                    else:
                        out["serena"] = await t("search_for_pattern", {"substring_pattern": CANARY, "restrict_search_to_code_files": False,
                                                                      "skip_ignored_files": False})
                await transport.close()
            return out

        try:
            out = asyncio.run(run())
        finally:
            shutil.rmtree(CANARY_DIR, ignore_errors=True)
            shutil.rmtree("/mnt/c/ai_tools/serena/home/projects/w2_01c_canary_project", ignore_errors=True)
        self.assertIn("visible_symbol", out["graph"], out["index"])
        self.assertNotIn("hidden_", out["graph"])
        self.assertGreater(out["db_files"], 0)
        self.assertFalse(out["db_leak"])
        for key in ("code", "serena"):
            for i in range(1, 8):
                self.assertNotIn(f"{CANARY}{i}", out[key], key)


class D_Playwright(unittest.TestCase):
    def test_version_and_isolation(self):
        base = "/mnt/c/ai_tools/agent/playwright"
        version = json.loads(pathlib.Path(base, "node_modules/@playwright/mcp/package.json").read_text())["version"]
        self.assertGreaterEqual(tuple(int(x) for x in version.split(".")), (0, 0, 40))
        inner = pathlib.Path(base, "pw-mcp-inner.sh").read_text()
        # Chromium's own sandbox cannot start inside the agent sandbox (no userns); the outer bubblewrap is the boundary.
        self.assertIn("agent-run", pathlib.Path(base, "pw-mcp-gated").read_text())
        self.assertNotIn("--remote-debugging", inner)

    def test_brave_cdp_launcher(self):
        s = pathlib.Path(GW_DIR, "brave-cdp").read_text()
        for flag in ("--remote-debugging-address=127.0.0.1", "--remote-debugging-port=9222", "--password-store=basic"):
            self.assertIn(flag, s)
        self.assertNotIn("--no-sandbox", s)


class E_Context7(unittest.TestCase):
    def test_daily_online_lists_two_tools_without_calling_out(self):
        self.assertEqual(sorted(t["name"] for t in rpc("docs_online", "tools/list")["tools"]), ["query-docs", "resolve-library-id"])


class Z_IdleExit(unittest.TestCase):
    def test_serena_exits_and_releases_memory(self):
        via("serena", "get_symbols_overview", {"relative_path": "tests/test_engine_switch_guard.py"})
        # only this test's own client (probe): a CLI that happens to be running keeps its own backend alive
        mine = "serena-probe"
        pids = scope_pids(mine)
        self.assertTrue(pids)
        deadline = time.time() + 180 + 75
        while time.time() < deadline and scopes(mine):
            time.sleep(5)
        self.assertEqual(scopes(mine), [])
        self.assertEqual([p for p in pids if os.path.exists(f"/proc/{p}")], [])


if __name__ == "__main__":
    unittest.main()
