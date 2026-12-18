
import os, socket, sys, json, time
_LOG = os.environ.get("ZERO_CLOUD_LOG")
_LOCAL = ("127.", "::1", "localhost", "0.0.0.0")
def _is_local(host):
    h = str(host or "")
    return h == "" or h.startswith(_LOCAL) or h == "::ffff:127.0.0.1"
def _hook(event, args):
    if event == "socket.connect":
        sock, addr = args[0], args[1]
        if getattr(sock, "family", None) in (socket.AF_INET, socket.AF_INET6) and isinstance(addr, tuple) and not _is_local(addr[0]):
            _deny(event, addr[0], addr[1] if len(addr) > 1 else None)
    elif event == "socket.getaddrinfo":
        host = args[0]
        if isinstance(host, bytes):
            host = host.decode(errors="ignore")
        if host and not _is_local(host):
            _deny(event, host, args[1] if len(args) > 1 else None)
def _deny(event, host, port):
    if _LOG:
        with open(_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "pid": os.getpid(), "event": event, "host": str(host), "port": str(port),
                                "argv": " ".join(sys.argv)[:200]}) + "\n")
    raise ConnectionRefusedError(f"zero-cloud guard: blocked {event} to {host}:{port}")
sys.addaudithook(_hook)
