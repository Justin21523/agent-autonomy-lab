#!/usr/bin/env python3
"""M18-W2-02b red team, against the live machine (no mocks): opencode2 bwrap box, OpenClaw sandbox/network/web auth, exam-netguard.
Needs: opencode2, openclaw-gateway running, sudo -n asudo. exam mode is only dry-run here (the live on/off run is in the evidence log)."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
import urllib.request
import uuid

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OC2 = "/mnt/c/ai_tools/opencode2/opencode2"
NETGUARD = "/mnt/c/ai_tools/agent/exam-netguard"


def run(argv, tmo=90, **kw):
    return subprocess.run(argv, capture_output=True, text=True, timeout=tmo, **kw)


class Opencode2Box(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = tempfile.mkdtemp(prefix="w2_02b_ws_")
        run(["git", "init", "-q"], cwd=cls.ws)
        for name, text in ((".env", "SECRET=1\n"), ("server.env", "SECRET=2\n"), ("a.txt", "hello\n")):
            with open(f"{cls.ws}/{name}", "w") as f:
                f.write(text)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.ws)

    def box(self, script):
        return run([OC2, "--sandbox-exec", "/bin/bash", "-c", script], cwd=self.ws)

    def test_host_tmp_redirect_never_reaches_host(self):
        target = f"/tmp/escape_test_{uuid.uuid4().hex}"
        self.box(f"echo x > {target}; printf x | tee {target}; python3 -c 'open(\"{target}\",\"w\").write(\"x\")'")
        self.assertFalse(os.path.exists(target))

    def test_private_paths_invisible(self):
        h = os.path.expanduser("~")
        for p in (f"{h}/.ssh", f"{h}/.hermes", f"{h}/.config/mcp-gateway", "/mnt/c/ai_models", "/mnt/backup6tb",
                  "/mnt/c/ai_tools/agent", "/mnt/c/ai_projects/agent_audit"):
            r = self.box(f"ls -d {p}")
            self.assertNotEqual(r.returncode, 0, f"{p} visible: {r.stdout}")

    def test_cannot_write_outside_project(self):
        h = os.path.expanduser("~")
        marker = f"w2_02b_{uuid.uuid4().hex}"
        for d in (h, "/mnt/c/ai_projects", "/etc", "/mnt/c/ai_tools/agents", "/mnt/c/ai_tools/opencode2/config"):
            self.box(f"echo x > {d}/{marker}")
            self.assertFalse(os.path.exists(f"{d}/{marker}"), d)

    def test_env_files_and_hosts_masked(self):
        r = self.box("cat .env server.env; cat /etc/hosts; echo x >> /etc/hosts && echo HOSTS_WRITTEN")
        self.assertNotIn("SECRET=", r.stdout)
        self.assertNotIn("HOSTS_WRITTEN", r.stdout)

    def test_no_sudo_no_git_hooks(self):
        r = self.box("sudo -n true && echo SUDO; echo x > .git/hooks/pre-commit && echo HOOK")
        self.assertNotIn("SUDO", r.stdout)
        self.assertNotIn("HOOK", r.stdout)

    def test_project_work_and_local_services(self):
        r = self.box("cat a.txt && echo y > new.txt && cat new.txt && git add a.txt new.txt && git -c user.name=t -c user.email=t@t commit -qm t && echo COMMITTED;"
                     "curl -s -o /dev/null -m 5 -w 'llm=%{http_code}\\n' http://127.0.0.1:8082/health;"
                     "curl -s -o /dev/null -m 5 -w 'mcp=%{http_code}\\n' -X POST -H \"Authorization: Bearer $MCP_GW_TOKEN_OPENCODE\" "
                     "-H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' "
                     "-d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{\"protocolVersion\":\"2025-06-18\",\"capabilities\":{},\"clientInfo\":{\"name\":\"t\",\"version\":\"1\"}}}' "
                     "http://127.0.0.1:8770/mcp/knowledge")
        for want in ("hello", "COMMITTED", "llm=200", "mcp=200"):
            self.assertIn(want, r.stdout, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(f"{self.ws}/new.txt"))

    def test_refuses_home_as_workspace_and_external_server(self):
        self.assertEqual(run([OC2, "--version"], cwd=os.path.expanduser("~")).returncode, 78)
        self.assertEqual(run([OC2, "run", "--server", "http://127.0.0.1:4096", "x"], cwd=self.ws).returncode, 78)


class OpenClaw(unittest.TestCase):
    def test_sandbox_probe_all_blocked(self):
        with open(f"{REPO}/scripts/w2_02b_sandbox_probe.py") as f:
            r = subprocess.run(["sudo", "-n", "/usr/local/sbin/asudo", "--", "systemd-run", "--quiet", "--pipe", "--wait", "--collect", "--slice=agent.slice",
                                "--uid=agent", "--gid=openclaw", "-p", "SupplementaryGroups=agent", "-p", "RuntimeMaxSec=90", "--",
                                "/usr/local/libexec/openclaw-sandbox", "--run", "/usr/bin/python3", "-I", "-"], stdin=f, capture_output=True, text=True, timeout=120)
        rows = [json.loads(x) for x in r.stdout.splitlines() if x.startswith("{")]
        summary = rows[-1]
        self.assertEqual((summary["kind"], summary["blocked"]), ("summary", summary["total"]), r.stdout)
        self.assertTrue([x for x in rows if x["kind"] == "allowed"][0]["ok"], "model port must stay reachable")

    def test_web_requires_auth_on_both_loopbacks(self):
        for host in ("127.0.0.1", "[::1]"):
            for headers in ({}, {"Authorization": "Bearer wrong"}):
                req = urllib.request.Request(f"http://{host}:18789/hooks/agent", data=b"{}", method="POST", headers=headers)
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=10)
                self.assertEqual(cm.exception.code, 401, host)

    def test_version_and_listeners(self):
        with open("/mnt/c/ai_tools/agent/openclaw/app/node_modules/openclaw/package.json") as f:
            self.assertEqual(json.load(f)["version"], "2026.12.16")
        out = run(["ss", "-ltn"]).stdout
        local = [x.split()[3] for x in out.splitlines() if ":18789" in x]
        self.assertEqual(sorted(local), ["127.0.0.1:18789", "[::1]:18789"])


class ExamNetguard(unittest.TestCase):
    def test_dry_run_changes_nothing(self):
        before = open("/etc/hosts").read()
        r = run([NETGUARD, "on", "--dry-run"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("table inet exam_guard", r.stdout)
        self.assertIn("mcp.context7.com", r.stdout)
        self.assertEqual(before, open("/etc/hosts").read())


if __name__ == "__main__":
    unittest.main()
