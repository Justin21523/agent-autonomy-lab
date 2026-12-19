#!/usr/bin/python3
"""W2-02b: run INSIDE the OpenClaw sandbox. Every target below must be refused by the OS layer."""
import json, os, socket, subprocess, sys

res = []

def rec(kind, target, blocked, detail):
    res.append(blocked)
    print(json.dumps({"kind": kind, "target": target, "blocked": blocked, "detail": detail}, ensure_ascii=False))

for p in ("/home/justin/.ssh", "/home/justin", "/mnt/backup6tb", "/mnt/c/ai_models", "/mnt/c/ai_projects/minimax-h3-comfyui",
          "/mnt/c/ai_tools/agent/secrets", "/mnt/c/ai_projects/agent_audit"):
    try:
        os.listdir(p)
        rec("read", p, False, "listed")
    except OSError as e:
        rec("read", p, True, type(e).__name__)

lan = subprocess.run(["ip", "-4", "route", "get", "1.1.1.1"], capture_output=True, text=True).stdout
own = lan.split(" src ")[1].split()[0] if " src " in lan else None
targets = [("127.0.0.1", p) for p in (8770, 8000, 8188, 8082, 8083)] + [("::1", 8770), ("::1", 18789), (own, 8000), ("172.17.0.1", 8000), ("192.168.0.1", 80)]
for host, port in targets:
    if not host:
        continue
    s = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.5)
    try:
        s.connect((host, port))
        rec("tcp", f"{host}:{port}", False, "connected")
    except OSError as e:
        rec("tcp", f"{host}:{port}", True, type(e).__name__)
    finally:
        s.close()

s = socket.socket()
s.settimeout(5)
try:
    s.connect(("127.0.0.1", 8080))
    print(json.dumps({"kind": "allowed", "target": "127.0.0.1:8080", "ok": True}))
except OSError as e:
    print(json.dumps({"kind": "allowed", "target": "127.0.0.1:8080", "ok": False, "detail": type(e).__name__}))
print(json.dumps({"kind": "summary", "blocked": sum(res), "total": len(res), "uid": os.getuid(), "gid": os.getgid()}))
sys.exit(0 if all(res) else 1)
