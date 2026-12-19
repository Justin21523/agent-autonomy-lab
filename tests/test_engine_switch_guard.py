#!/usr/bin/env python3
"""Scenario tests for the engine-switch ComfyUI idle guard. Every external command is a stub on PATH:
nothing is switched.  Override the script under test with ENGINE_SWITCH=<path>."""
import os, subprocess, tempfile, unittest

SCRIPT = os.environ.get("ENGINE_SWITCH", "/mnt/c/ai_tools/ai-launcher/engine-switch")
COMFY_PROC = "python /mnt/c/ai_tools/comfyui-next/venv/bin/python main.py --port 8188"
H3_PROC = "python3 /mnt/c/ai_projects/minimax-h3-comfyui/backend/.venv/bin/uvicorn h3_studio.main:app"


def run(queue="idle", unit="active", procs=(H3_PROC,), listening=False, leases="none"):
    with tempfile.TemporaryDirectory() as d:
        def stub(name, body):
            path = os.path.join(d, name)
            with open(path, "w") as f:
                f.write("#!/usr/bin/env bash\n" + body + "\n")
            os.chmod(path, 0o755)
        stub("ai-llm", '[ "$1" = status ] && { echo "active profile: iq3s (x)"; exit 0; }; echo "SWITCHED $1"')
        stub("gpu-lease", f"printf '  ComfyUI /queue: {queue} (running=0, pending=0)\\n  leases: {leases}\\n  waiting: none\\n'")
        stub("systemctl", f'[ "$1" = --user ] && {{ echo {unit}; exit 0; }}; exit 3')
        stub("ps", "cat <<'P'\n" + "\n".join(procs) + "\nP")
        stub("ss", "echo 'LISTEN 0 1 127.0.0.1:8188'" if listening else "true")
        r = subprocess.run(["bash", SCRIPT, "fast"], capture_output=True, text=True,
                           env={**os.environ, "PATH": d + ":/usr/bin:/bin"})
        return r.returncode, r.stdout + r.stderr


class Guard(unittest.TestCase):
    def assertSwitched(self, res):
        self.assertEqual(res[0], 0, res[1]); self.assertIn("SWITCHED fast", res[1])

    def assertRefused(self, res):
        self.assertEqual(res[0], 3, res[1]); self.assertNotIn("SWITCHED", res[1])

    def test_active_idle_switches(self):
        self.assertSwitched(run(procs=(COMFY_PROC, H3_PROC), listening=True))

    def test_active_busy_refused(self):
        self.assertRefused(run(queue="busy", procs=(COMFY_PROC,), listening=True))

    def test_active_unreachable_refused(self):
        self.assertRefused(run(queue="down", unit="active", procs=(COMFY_PROC,)))
        self.assertRefused(run(queue="down", unit="active", procs=()))

    def test_stopped_no_process_switches(self):
        for unit in ("inactive", "failed"):
            self.assertSwitched(run(queue="down", unit=unit))

    def test_transitional_state_refused(self):
        for unit in ("activating", "deactivating", "unknown"):
            self.assertRefused(run(queue="down", unit=unit))

    def test_stopped_but_stray_process_refused(self):
        self.assertRefused(run(queue="down", unit="inactive", procs=(COMFY_PROC,)))

    def test_stopped_but_port_listening_refused(self):
        self.assertRefused(run(queue="down", unit="inactive", listening=True))

    def test_timeout_reported_as_busy_refused(self):
        self.assertRefused(run(queue="busy", unit="inactive"))

    def test_stopped_but_lease_held_refused(self):
        self.assertRefused(run(queue="down", unit="inactive", leases="#1 HIGH x"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
