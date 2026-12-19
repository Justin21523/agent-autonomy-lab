"""M18-W1-01 fault-injection suite for the :8082 sidecar.  Offline and reproducible: a local Mock Upstream plays Strata / vLLM / llama.cpp
(DR-M18-1 Tier 5 FAULT-CHAOS).  The sidecar under test runs as a real subprocess on random ports, so this is black-box over HTTP.

    SIDECAR_DIR=<dir>   which sidecar tree to test (default /mnt/c/ai_tools/ai-llm/sidecar; the "Before" run uses the pre-change snapshot)
    W101_EVIDENCE_DIR   if set, measurements (RSS etc.) are written there as json

These are *synthetic* fault injections (reproducible Before); real-traffic evidence is separate (W1-00 inventory + canary on the shadow port).
"""
import base64
import http.client
import io
import json
import os
import random
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import asyncio

import pytest

SIDECAR_DIR = os.environ.get("SIDECAR_DIR", "/mnt/c/ai_tools/ai-llm/sidecar")
EVIDENCE = os.environ.get("W101_EVIDENCE_DIR")


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def load(name):
    """Import a sidecar module from SIDECAR_DIR; a missing module is a test failure (that is the Before signal)."""
    if SIDECAR_DIR not in sys.path:
        sys.path.insert(0, SIDECAR_DIR)
    try:
        return __import__(name)
    except ImportError as ex:
        raise AssertionError(f"sidecar module '{name}' not available in {SIDECAR_DIR}: {ex}")


# ============================================================================================== Mock Upstream
class Mock:
    """Scripted engine.  script(case, [resp, ...]): one entry consumed per call carrying `X-Mock-Case: <case>`; the last one repeats."""

    def __init__(self):
        self.port = free_port()
        self.requests = []            # {"path","headers","json","case"}
        self.scripts = {}
        self.counts = {}
        self.aborted = set()
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()
        assert self.ready.wait(5)

    def reset(self):
        self.requests.clear(); self.scripts.clear(); self.counts.clear(); self.aborted.clear()

    def script(self, case, resps):
        self.scripts[case] = resps; self.counts[case] = 0

    def _run(self):
        asyncio.set_event_loop(self.loop)
        srv = self.loop.run_until_complete(asyncio.start_server(self._handle, "127.0.0.1", self.port))
        self.ready.set()
        self.loop.run_forever()

    async def _handle(self, r, w):
        try:
            head = await r.readuntil(b"\r\n\r\n")
            lines = head.decode("latin-1").split("\r\n")
            method, path, _ = lines[0].split(" ", 2)
            h = {k.strip().lower(): v.strip() for k, v in (x.split(":", 1) for x in lines[1:] if ":" in x)}
            n = int(h.get("content-length", "0") or 0)
            body = await r.readexactly(n) if n else b""
            try: js = json.loads(body) if body else None
            except Exception: js = None
            case = h.get("x-mock-case", "")
            self.requests.append({"path": path, "headers": h, "json": js, "case": case, "method": method})
            if path.startswith("/v1/models"):
                return await self._send(w, 200, {"object": "list", "data": [{"id": "qwen-local", "meta": {"n_ctx": 262144}}]})
            if path in ("/unload", "/load") or path.startswith("/slots/"):
                return await self._send(w, 200, {"ok": True})
            seq = self.scripts.get(case)
            if not seq:
                return await self._send(w, 404, {"error": {"message": f"no script for case '{case}'"}})
            i = min(self.counts[case], len(seq) - 1); self.counts[case] += 1
            resp = seq[i]
            if resp["kind"] == "status":
                return await self._send(w, resp["status"], resp["body"])
            if resp["kind"] == "json":
                return await self._send(w, 200, resp["body"])
            if resp["kind"] == "sse":
                w.write(b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\ncache-control: no-cache\r\nconnection: close\r\n\r\n")
                for ch in resp["chunks"]:
                    if r.at_eof():                              # the sidecar hung up on us (budget cap)
                        self.aborted.add(case); return
                    w.write(b"data: " + json.dumps(ch).encode() + b"\n\n"); await w.drain()
                    await asyncio.sleep(resp.get("delay", 0))
                if (js or {}).get("stream_options", {}).get("include_usage") and resp.get("usage"):
                    w.write(b"data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "choices": [], "usage": resp["usage"]}).encode() + b"\n\n")
                w.write(b"data: [DONE]\n\n"); await w.drain()
        except Exception:
            pass
        finally:
            try: w.close()
            except Exception: pass

    async def _send(self, w, status, obj):
        b = json.dumps(obj).encode()
        w.write(f"HTTP/1.1 {status} X\r\ncontent-type: application/json\r\ncontent-length: {len(b)}\r\nconnection: close\r\n\r\n".encode() + b)
        await w.drain()

    def chat_requests(self):
        return [q for q in self.requests if q["path"].endswith("/chat/completions")]


def ck(delta=None, finish=None, **extra):
    return {"id": "cmpl-1", "object": "chat.completion.chunk", "created": 1, "model": "qwen-local",
            "choices": [{"index": 0, "delta": delta if delta is not None else {}, "finish_reason": finish}], **extra}


def sse_resp(chunks, usage=None):
    return {"kind": "sse", "chunks": chunks, "usage": usage}


def json_resp(content=None, reasoning=None, tool_calls=None, finish="stop", usage=None):
    m = {"role": "assistant", "content": content}
    if reasoning is not None: m["reasoning_content"] = reasoning
    if tool_calls is not None: m["tool_calls"] = tool_calls
    return {"kind": "json", "body": {"id": "cmpl-1", "object": "chat.completion", "created": 1, "model": "qwen-local",
                                     "choices": [{"index": 0, "message": m, "finish_reason": finish}],
                                     "usage": usage or {"prompt_tokens": 11, "completion_tokens": 22, "total_tokens": 33}}}


# ============================================================================================== sidecar process fixture
class Sidecar:
    def __init__(self, mock, engine="iq3s", extra_env=None):
        self.mock = mock
        self.port, self.trace_port = free_port(), free_port()
        self.tmp = tempfile.mkdtemp(prefix="w101_")
        self.logdir = os.path.join(self.tmp, "logs")
        self.frames = os.path.join(self.tmp, "frames")
        env = dict(os.environ, SIDECAR_ENGINE_OVERRIDE=engine, SIDECAR_FRAME_DIR=self.frames, PYTHONUNBUFFERED="1")
        env.update(extra_env or {})
        self.p = subprocess.Popen([sys.executable, os.path.join(SIDECAR_DIR, "sidecar.py"), "--listen-port", str(self.port),
                                   "--upstream-port", str(mock.port), "--trace-port", str(self.trace_port),
                                   "--trace-dir", os.path.join(self.tmp, "trace"), "--log-dir", self.logdir],
                                  env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=SIDECAR_DIR)
        for _ in range(80):
            try:
                if self.get("/__sidecar/health")[0] == 200: break
            except Exception: pass
            time.sleep(0.1)
        else:
            self.stop(); raise RuntimeError("sidecar did not start: " + (self.p.stdout.read().decode(errors="replace") if self.p.poll() is not None else ""))

    def stop(self):
        self.p.terminate()
        try: self.p.wait(5)
        except Exception: self.p.kill()

    def get(self, path, port=None):
        c = http.client.HTTPConnection("127.0.0.1", port or self.port, timeout=20)
        c.request("GET", path); r = c.getresponse(); b = r.read(); c.close()
        return r.status, b

    def chat(self, body, case, headers=None, timeout=60):
        """-> dict(status, json|None, reasoning, content, tool_calls, finish, chunks, usage_chunks, raw)"""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        h = {"Content-Type": "application/json", "X-Mock-Case": case, "User-Agent": "pytest-w101/1.0"}
        h.update(headers or {})
        c.request("POST", "/v1/chat/completions", json.dumps(body), h)
        r = c.getresponse(); raw = r.read(); c.close()
        out = {"status": r.status, "raw": raw, "json": None, "reasoning": "", "content": "", "tool_calls": [], "finish": None,
               "chunks": [], "usage_chunks": 0, "role_chunks": []}
        ct = r.getheader("content-type", "")
        if "event-stream" in ct:
            calls = {}
            for line in raw.decode("utf-8", "replace").split("\n"):
                if not line.startswith("data:") or "[DONE]" in line: continue
                o = json.loads(line[5:]); out["chunks"].append(o)
                if not o.get("choices"):
                    if o.get("usage"): out["usage_chunks"] += 1
                    continue
                ch = o["choices"][0]; d = ch.get("delta") or {}
                out["reasoning"] += d.get("reasoning_content") or ""; out["content"] += d.get("content") or ""
                if d.get("role"): out["role_chunks"].append(len(out["chunks"]) - 1)
                for tc in d.get("tool_calls") or []:
                    e = calls.setdefault(tc["index"], {"id": None, "name": "", "arguments": ""})
                    e["id"] = tc.get("id") or e["id"]; e["name"] += (tc.get("function") or {}).get("name") or ""
                    e["arguments"] += (tc.get("function") or {}).get("arguments") or ""
                out["finish"] = ch.get("finish_reason") or out["finish"]
            out["tool_calls"] = [calls[k] for k in sorted(calls)]
        else:
            try: out["json"] = json.loads(raw)
            except Exception: pass
            if out["json"] and out["json"].get("choices"):
                ch = out["json"]["choices"][0]; m = ch.get("message") or {}
                out["content"] = m.get("content") or ""; out["reasoning"] = m.get("reasoning_content") or ""
                out["tool_calls"] = [{"id": t["id"], "name": t["function"]["name"], "arguments": t["function"]["arguments"]} for t in (m.get("tool_calls") or [])]
                out["finish"] = ch.get("finish_reason")
        return out

    def last_log(self, n=1):
        for _ in range(30):
            try:
                fs = sorted(f for f in os.listdir(self.logdir) if f.endswith(".jsonl"))
                rows = [json.loads(l) for f in fs for l in open(os.path.join(self.logdir, f)) if l.strip()]
                rows = [r for r in rows if r.get("path", "").endswith("/chat/completions") and "ms" in r]
                if len(rows) >= n: return rows[-1] if n == 1 else rows
            except Exception: pass
            time.sleep(0.1)
        return {}


@pytest.fixture(scope="module")
def mock():
    return Mock()


@pytest.fixture()
def sc(mock):
    mock.reset()
    s = Sidecar(mock)
    yield s
    s.stop()


TOOLS = [{"type": "function", "function": {"name": "write_file", "description": "w", "parameters": {
    "type": "object", "properties": {"path": {"type": "string", "pattern": "[a-z_./]+\\.py"}, "content": {"type": "string"}}, "required": ["path", "content"]}}}]
BASE = {"model": "llm-local/iq3s", "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "hello"}]}


def req(**kw):
    b = json.loads(json.dumps(BASE)); b.update(kw); return b


# ============================================================================================== Case 1 : empty content
LONG_REASONING = "HEADMARK " + ("thinking about the problem step by step. " * 120) + " ... TAILMARK"


def case1_chunks():
    ch = [ck({"role": "assistant"})]
    for i in range(0, len(LONG_REASONING), 400):
        ch.append(ck({"reasoning_content": LONG_REASONING[i:i + 400]}))
    ch.append(ck({}, "length"))
    return ch


@pytest.mark.parametrize("stream", [True, False])
def test_case1_empty_content_rescue(sc, mock, stream):
    """Failure 3: finish_reason=length, content="", long reasoning, no tool_calls -> one transparent thinking-off rescue."""
    first = sse_resp(case1_chunks()) if stream else json_resp(content="", reasoning=LONG_REASONING, finish="length")
    second = (sse_resp([ck({"role": "assistant"}), ck({"content": "OK-"}), ck({"content": "ANSWER"}), ck({}, "stop")])
              if stream else json_resp(content="OK-ANSWER", finish="stop"))
    mock.script("c1", [first, second])
    r = sc.chat(req(stream=stream, max_tokens=4096, reasoning_effort="medium"), "c1")
    assert r["status"] == 200
    assert r["content"] == "OK-ANSWER", "client must receive the rescued answer, not an empty body"
    assert r["finish"] == "stop"
    cr = mock.chat_requests()
    assert len(cr) == 2, "exactly one rescue retry"
    j = cr[1]["json"]
    assert j["chat_template_kwargs"]["enable_thinking"] is False
    assert j.get("reasoning_effort") == "none" and "reasoning_budget_tokens" not in j
    last = j["messages"][-1]["content"]
    assert "TAILMARK" in last and "HEADMARK" not in last, "only the last <=600 chars of reasoning go back"
    assert len(last) < 1100
    log = sc.last_log()
    assert "empty_content_rescue" in (log.get("rescue_event") or "")
    assert log.get("content_chars") == len("OK-ANSWER") and log.get("finish_reason") == "stop"


# ============================================================================================== Case 2 : think swallows tool call
CALL = '{"name": "write_file", "arguments": {"path": "a.py", "content": "print(1)"}}'


@pytest.mark.parametrize("where", ["reasoning_content", "content_unclosed_think"])
@pytest.mark.parametrize("stream", [True, False])
def test_case2_think_swallows_tool_call(sc, mock, where, stream):
    """Failure 3: a complete <tool_call> inside an unclosed <think>, upstream tool_calls=[] -> synthesised tool_calls, no retry."""
    text = "let me plan.\n<tool_call>" + CALL + "</tool_call>"
    if where == "reasoning_content":
        chunks = [ck({"role": "assistant"}), ck({"reasoning_content": text[:20]}), ck({"reasoning_content": text[20:]}), ck({}, "stop")]
        one = sse_resp(chunks) if stream else json_resp(content="", reasoning=text, tool_calls=[])
    else:
        t = "<think>" + text
        chunks = [ck({"role": "assistant"}), ck({"content": t[:25]}), ck({"content": t[25:]}), ck({}, "stop")]
        one = sse_resp(chunks) if stream else json_resp(content=t, tool_calls=[])
    mock.script("c2", [one])
    r = sc.chat(req(stream=stream, tools=TOOLS, max_tokens=8192), "c2")
    assert r["status"] == 200
    assert len(r["tool_calls"]) == 1, f"tool call must be rescued, got {r['tool_calls']} / content={r['content']!r}"
    tc = r["tool_calls"][0]
    assert tc["name"] == "write_file" and json.loads(tc["arguments"]) == {"path": "a.py", "content": "print(1)"}
    assert r["finish"] == "tool_calls"
    assert "<tool_call>" not in r["content"]
    assert len(mock.chat_requests()) == 1, "swallowed tool call is recovered locally, no upstream retry"


def test_case2_unclosed_tool_block_not_executed():
    sg = load("stream_guard")
    assert sg.swallowed_tool_calls("x <tool_call>" + CALL, TOOLS) == []                      # no closing tag: must NOT be executed
    assert sg.swallowed_tool_calls("<tool_call>" + CALL.replace("write_file", "rm_rf") + "</tool_call>", TOOLS) == []   # unknown tool


# ============================================================================================== Case 3 : truncated tool call
def case3_stream(partial=True):
    return [ck({"tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": {"name": "write_file", "arguments": '{"path":"big.py","content":"AAAA'}}]}),
            ck({"tool_calls": [{"index": 0, "function": {"arguments": "BBBBBBBB"}}]}),
            ck({}, "length")]


GOOD_CALL = [ck({"role": "assistant"}),
             ck({"tool_calls": [{"index": 0, "id": "call_2", "type": "function", "function": {"name": "write_file", "arguments": '{"path":"a.py",'}}]}),
             ck({"tool_calls": [{"index": 0, "function": {"arguments": '"content":"x"}'}}]}), ck({}, "tool_calls")]


def test_case3_truncated_tool_call_retry_once(sc, mock):
    """Failure 2: tool_calls cut by length -> fragment is discarded (never forwarded), one low-thinking corrective retry."""
    mock.script("c3", [sse_resp(case3_stream()), sse_resp(GOOD_CALL)])
    r = sc.chat(req(stream=True, tools=TOOLS, max_tokens=4096, reasoning_effort="medium"), "c3")
    assert r["status"] == 200
    assert len(r["tool_calls"]) == 1
    args = json.loads(r["tool_calls"][0]["arguments"])
    assert args == {"path": "a.py", "content": "x"}
    assert "AAAA" not in r["raw"].decode() and "BBBB" not in r["raw"].decode(), "truncated fragment must never reach the client"
    assert r["finish"] == "tool_calls"
    cr = mock.chat_requests()
    assert len(cr) == 2
    j = cr[1]["json"]
    assert j["reasoning_effort"] == "low" and j.get("reasoning_budget_tokens") == 1024
    assert "[SIDECAR_RECOVERY]" in j["messages"][-1]["content"] and "full-file" in j["messages"][-1]["content"]
    assert "rescue" not in str(j["messages"][:-1])
    log = sc.last_log()
    assert "tool_truncation_retry" in (log.get("rescue_event") or "") and log.get("tool_calls_count") == 1


def test_case3_retry_is_bounded(sc, mock):
    mock.script("c3b", [sse_resp(case3_stream())])             # every attempt truncates
    r = sc.chat(req(stream=True, tools=TOOLS, max_tokens=4096), "c3b")
    assert len(mock.chat_requests()) == 2, "at most ONE internal retry"
    assert r["tool_calls"] == [] and r["finish"] == "length"
    assert "[sidecar]" in r["content"], "failure must be explicit, not silent"
    assert "AAAA" not in r["raw"].decode()


def test_case3_first_tool_chunk_has_role(sc, mock):
    mock.script("c3c", [sse_resp([ck({"tool_calls": [{"index": 0, "id": "call_9", "type": "function", "function": {"name": "write_file", "arguments": '{"path":"a.py","content":"x"}'}}]}),
                                  ck({}, "tool_calls")])])
    r = sc.chat(req(stream=True, tools=TOOLS), "c3c")
    first_tool = next(c for c in r["chunks"] if c["choices"] and c["choices"][0]["delta"].get("tool_calls"))
    assert first_tool["choices"][0]["delta"].get("role") == "assistant" or (r["role_chunks"] and r["role_chunks"][0] < r["chunks"].index(first_tool))


def test_case3_nonstream_truncated_tool_call(sc, mock):
    bad = [{"id": "call_1", "type": "function", "function": {"name": "write_file", "arguments": '{"path":"big.py","content":"AAAA'}}]
    good = [{"id": "call_2", "type": "function", "function": {"name": "write_file", "arguments": '{"path":"a.py","content":"x"}'}}]
    mock.script("c3d", [json_resp(content=None, tool_calls=bad, finish="length"), json_resp(content=None, tool_calls=good, finish="tool_calls")])
    r = sc.chat(req(tools=TOOLS, max_tokens=4096), "c3d")
    assert len(r["tool_calls"]) == 1 and json.loads(r["tool_calls"][0]["arguments"])["path"] == "a.py"
    assert len(mock.chat_requests()) == 2


# ============================================================================================== Case 4 : vision
def png_ui(w=3840, h=2160):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), (30, 30, 36)); d = ImageDraw.Draw(im)
    for i in range(0, h, 120):
        d.rectangle((40, i + 10, w - 40, i + 90), fill=(60 + i % 90, 70, 110)); d.text((60, i + 40), f"row {i}  Button  OK", fill=(240, 240, 240))
    b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


def png_photo(w=1600, h=900):
    from PIL import Image
    rnd = random.Random(7)
    im = Image.frombytes("RGB", (w, h), bytes(rnd.getrandbits(8) for _ in range(w * h * 3)))
    b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


def data_url(raw, mime="image/png"):
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


def img_msg(raw, text="look"):
    return {"role": "user", "content": [{"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": data_url(raw)}}]}


def decode_url(url):
    from PIL import Image
    head, b64 = url.split(",", 1)
    im = Image.open(io.BytesIO(base64.b64decode(b64)))
    return head, im.size, im.format


def upstream_images(j):
    out = []
    for m in j["messages"]:
        if isinstance(m.get("content"), list):
            for p in m["content"]:
                if p.get("type") == "image_url": out.append(p["image_url"]["url"])
    return out


def ok_resp():
    return json_resp(content="seen", finish="stop")


def test_case4_resize_32px_and_two_round_window(sc, mock):
    raw = png_ui()
    msgs = [{"role": "system", "content": "s"}, img_msg(raw, "turn1"), {"role": "assistant", "content": "a1"}, img_msg(raw, "turn2"),
            {"role": "assistant", "content": "a2"}, img_msg(raw, "turn3")]
    mock.script("c4", [ok_resp()])
    r = sc.chat({"model": "llm-local/iq3s", "messages": msgs}, "c4")
    assert r["status"] == 200
    j = mock.chat_requests()[0]["json"]
    urls = upstream_images(j)
    assert len(urls) == 2, "only the newest 2 rounds stay as pixels"
    for u in urls:
        head, size, fmt = decode_url(u)
        assert size == (1408, 768) and size[0] % 32 == 0 and size[1] % 32 == 0
        assert fmt == "PNG" and "image/png" in head, "UI/text screenshot -> PNG"
    old = json.dumps(j["messages"][1])
    m = re.search(r"\[Archived visual frame: (\S+/[0-9a-f]{64}\.jpg) \| 1408x768\]", old)
    assert m, f"oldest image must become a path placeholder: {old[:300]}"
    assert os.path.exists(m.group(1))
    log = sc.last_log()
    assert (log.get("vision") or {}).get("archived") == 1


def test_case4_photo_becomes_jpeg_q85(sc, mock):
    mock.script("c4p", [ok_resp()])
    sc.chat({"model": "llm-local/iq3s", "messages": [img_msg(png_photo())]}, "c4p")
    u = upstream_images(mock.chat_requests()[0]["json"])[0]
    head, size, fmt = decode_url(u)
    assert fmt == "JPEG" and "image/jpeg" in head and size == (1408, 768), "photo/3D render -> JPEG"


def test_case4_pixel_cap_rejects_before_decode(sc, mock):
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (7000, 6000), (1, 2, 3)).save(b, "PNG")      # 42 MP, tiny on the wire
    mock.script("c4x", [ok_resp()])
    r = sc.chat({"model": "llm-local/iq3s", "messages": [img_msg(b.getvalue())]}, "c4x")
    assert r["status"] == 413 and "MP" in r["raw"].decode()
    assert mock.chat_requests() == []


def test_case4_blind_vlm_linter_alerts(sc, mock):
    mock.script("c4l", [ok_resp()])
    sc.chat({"model": "llm-local/iq3s", "messages": [{"role": "user", "content": "Read image file [image/png]\n[Current model does not support images. The image will be omitted from this request.]"}]}, "c4l")
    sc.chat({"model": "llm-local/iq3s", "messages": [{"role": "user", "content": "please look at the screenshot I took"}]}, "c4l")
    st, b = sc.get("/api/alerts", sc.trace_port)
    assert st == 200
    kinds = [a["kind"] for a in json.loads(b)["alerts"]]
    assert kinds.count("BLIND_VLM_LINT") >= 2


VERR = {"kind": "status", "status": 400, "body": {"error": {"message": "HTTP 400: the image position upload failed"}}}


def body_with_history():
    raw = png_ui(1920, 1080)
    return {"model": "llm-local/iq3s", "messages": [img_msg(raw, "t1"), {"role": "assistant", "content": "a"}, img_msg(raw, "t2")]}


def test_case4_heal_l1_keep_latest_image(sc, mock):
    mock.script("c4h1", [VERR, ok_resp()])
    r = sc.chat(body_with_history(), "c4h1")
    assert r["status"] == 200 and r["content"] == "seen"
    cr = mock.chat_requests()
    assert len(cr) == 2
    first, second = cr[0]["json"], cr[1]["json"]
    assert len(upstream_images(first)) == 2 and len(upstream_images(second)) == 1, "L1 keeps only the newest image"
    assert second.get("cache_prompt") is False
    assert "Archived visual frame" in json.dumps(second["messages"]) or "self-heal" in json.dumps(second["messages"]), "removed image is replaced visibly"
    assert "vision_heal_l1" in (sc.last_log().get("rescue_event") or "")


def test_case4_heal_l2_slot_reset_without_origin(sc, mock):
    mock.script("c4h2", [VERR, VERR, ok_resp()])
    r = sc.chat(body_with_history(), "c4h2")
    assert r["status"] == 200 and r["content"] == "seen"
    paths = [q["path"] for q in mock.requests]
    assert "/unload" in paths and "/load" in paths and paths.index("/unload") < paths.index("/load")
    for q in mock.requests:
        if q["path"] in ("/unload", "/load"):
            assert "origin" not in q["headers"], "Strata control endpoints must not carry an Origin header"
            assert q["headers"].get("content-type", "").startswith("application/json")
    assert all(len(upstream_images(q["json"])) >= 1 for q in mock.chat_requests()), "never strip all images"
    assert "vision_heal_l2" in (sc.last_log().get("rescue_event") or "")


def test_case4_circuit_breaker_no_silent_text_fallback(sc, mock):
    mock.script("c4h3", [VERR])                                  # engine keeps failing
    r = sc.chat(body_with_history(), "c4h3")
    assert r["status"] in (502, 503) and "VLM_CIRCUIT_FAILOVER" in r["raw"].decode()
    for q in mock.chat_requests():
        assert len(upstream_images(q["json"])) >= 1, "silent downgrade to text-only is forbidden"
    n = len(mock.chat_requests())
    r2 = sc.chat(body_with_history(), "c4h3")                    # breaker is OPEN: fail fast, explicit, nothing sent upstream
    assert r2["status"] in (502, 503) and "VLM_CIRCUIT_FAILOVER" in r2["raw"].decode()
    assert len(mock.chat_requests()) == n
    st, b = sc.get("/api/alerts", sc.trace_port)
    assert "VLM_CIRCUIT_FAILOVER" in [a["kind"] for a in json.loads(b)["alerts"]]
    assert "VLM_CIRCUIT_FAILOVER" in (sc.last_log().get("rescue_event") or "")


def test_case4_rss_peak_with_4k_images(sc, mock):
    mock.script("c4r", [ok_resp()])
    raw = png_ui()
    for i in range(3):
        sc.chat({"model": "llm-local/iq3s", "messages": [img_msg(raw + bytes([i]), f"t{i}")]}, "c4r")
    st, b = sc.get("/__sidecar/health")
    h = json.loads(b)
    assert h.get("rss_peak_kb"), "health must expose rss_peak_kb"
    peak_mb = h["rss_peak_kb"] / 1024
    if EVIDENCE:
        os.makedirs(EVIDENCE, exist_ok=True)
        json.dump({"rss_peak_mb_after_3x_4k_png": round(peak_mb, 1), "rss_now_mb": round(h.get("rss_kb", 0) / 1024, 1)}, open(os.path.join(EVIDENCE, "rss_4k.json"), "w"))
    assert peak_mb < 384, f"RSS peak {peak_mb:.0f} MB must stay below MemoryHigh=384M"


# ============================================================================================== Case 5 : thinking-budget invariant
@pytest.mark.parametrize("requested,max_tokens,expect", [(6144, 16384, 6144), (6144, 4096, 2048), (2048, 2048, 0), (1024, 1000, 0), (5000, None, 5000), (0, 8192, 0)])
def test_case5_invariant_formula(requested, max_tokens, expect):
    b = load("budget")
    assert b.effective_budget(requested, max_tokens) == max(0, min(requested, (max_tokens or 16384) - 2048)) == expect


@pytest.mark.parametrize("effort,exp", [("none", 0), ("low", 1024), ("medium", 2048), ("xhigh", 6144)])
def test_case5_effort_map(effort, exp):
    b = load("budget")
    pl = b.plan({"reasoning_effort": effort, "max_tokens": 32768})
    assert pl["budget"] == exp


def test_case5_phase_overrides_effort():
    b = load("budget")
    assert b.plan({"reasoning_effort": "xhigh", "max_tokens": 32768}, phase="low")["budget"] == 1024


@pytest.mark.parametrize("backend,key", [("llama_cpp", "thinking_budget_tokens"), ("vllm", "thinking_token_budget"), ("strata", "reasoning_budget_tokens")])
def test_case5_engine_formats(backend, key):
    b = load("budget")
    r = {"reasoning_effort": "medium", "max_tokens": 8192}
    b.apply(r, backend, b.plan(r))
    if backend == "vllm":                                       # M18-W1-01b: the engine rejects `key` with HTTP 400 -> never sent
        assert not set(b.BUDGET_KEYS) & set(r) and r["chat_template_kwargs"]["reasoning_effort"] == "medium"
    else:
        assert r[key] == 2048
    off = {"reasoning_effort": "none", "max_tokens": 8192, "reasoning_budget_tokens": 0}
    b.apply(off, backend, b.plan(off))
    assert off["chat_template_kwargs"]["enable_thinking"] is False
    if backend == "strata":
        assert "reasoning_budget_tokens" not in off and off["reasoning_effort"] == "none", "Strata: budget 0 means UNLIMITED -> key removed"
    assert off.get("reasoning_budget_tokens") != 0


def test_case5_strata_via_proxy(sc, mock):
    mock.script("c5", [ok_resp()])
    sc.chat(req(reasoning_effort="xhigh", max_tokens=4096), "c5")
    j = mock.chat_requests()[-1]["json"]
    assert j["reasoning_budget_tokens"] == 2048 and j["reasoning_effort"] == "xhigh"        # 6144 clamped to 4096-2048
    sc.chat(req(reasoning_effort="high", max_tokens=32768), "c5", headers={"X-Agent-Phase": "low"})
    assert mock.chat_requests()[-1]["json"]["reasoning_budget_tokens"] == 1024
    sc.chat(req(reasoning_effort="none", max_tokens=8192, reasoning_budget_tokens=0), "c5")
    j = mock.chat_requests()[-1]["json"]
    assert "reasoning_budget_tokens" not in j, "never send reasoning_budget_tokens: 0 to Strata"
    assert j["reasoning_effort"] == "none" and j["chat_template_kwargs"]["enable_thinking"] is False
    sc.chat(req(reasoning_effort="medium", max_tokens=2048), "c5")                          # no room left -> thinking off, not a 0 budget
    j = mock.chat_requests()[-1]["json"]
    assert "reasoning_budget_tokens" not in j and j["chat_template_kwargs"]["enable_thinking"] is False


def test_case5_reasoning_mirror_and_schema_anchor(sc, mock):
    mock.script("c5m", [sse_resp([ck({"role": "assistant"}), ck({"reasoning": "abc"}), ck({"content": "hi"}), ck({}, "stop")])])
    r = sc.chat(req(stream=True, tools=TOOLS), "c5m")
    assert r["reasoning"] == "abc"
    mirrored = [c for c in r["chunks"] if c["choices"] and "reasoning" in c["choices"][0]["delta"]]
    assert mirrored and all(c["choices"][0]["delta"].get("reasoning_content") == "abc" for c in mirrored)
    pat = mock.chat_requests()[-1]["json"]["tools"][0]["function"]["parameters"]["properties"]["path"]["pattern"]
    assert pat == "^(?:[a-z_./]+\\.py)$"


# ============================================================================================== telemetry
def test_telemetry_fields_usage_client_session(sc, mock):
    usage = {"prompt_tokens": 123, "completion_tokens": 45, "total_tokens": 168}
    mock.script("t1", [sse_resp([ck({"role": "assistant"}), ck({"reasoning_content": "r" * 10}), ck({"content": "hello"}), ck({}, "stop")], usage=usage)])
    r = sc.chat(req(stream=True), "t1", headers={"X-Agent-Phase": "low"})
    assert r["usage_chunks"] == 0, "client did not ask for usage: the injected usage chunk must not leak"
    assert mock.chat_requests()[-1]["json"].get("stream_options", {}).get("include_usage") is True
    log = sc.last_log()
    for k in ("finish_reason", "reasoning_chars", "content_chars", "tool_calls_count", "rescue_event", "usage", "client", "session"):
        assert k in log, f"jsonl is missing '{k}'"
    assert log["usage"]["prompt_tokens"] == 123 and log["usage"]["completion_tokens"] == 45
    assert log["finish_reason"] == "stop" and log["reasoning_chars"] == 10 and log["content_chars"] == 5 and log["tool_calls_count"] == 0
    r2 = sc.chat(req(stream=True, stream_options={"include_usage": True}), "t1")
    assert r2["usage_chunks"] == 1, "client asked for usage: exactly one usage chunk"


# ============================================================================================== M18-W1-01b : vllm has no upstream budget
BUDGET_KEYS = ("thinking_budget_tokens", "reasoning_budget_tokens", "thinking_token_budget")
FAST = {"model": "llm-local/fast", "messages": [{"role": "user", "content": "hello"}]}


def freq(**kw):
    b = json.loads(json.dumps(FAST)); b.update(kw); return b


@pytest.fixture()
def fast(mock):
    mock.reset()
    s = Sidecar(mock, engine="fast")
    yield s
    s.stop()


def think_chunks(n=200, usage=True, piece="step by step reasoning. ", per=8, tail=("content", "LATE")):
    """n reasoning chunks of `per` tokens each; usage=True adds vLLM's continuous_usage_stats."""
    out = [ck({"role": "assistant"})]
    for i in range(n):
        u = {"usage": {"prompt_tokens": 10, "completion_tokens": per * (i + 1), "total_tokens": 10 + per * (i + 1)}} if usage else {}
        out.append(ck({"reasoning_content": f"r{i:04d} " + piece}, **u))
    out += [ck({tail[0]: tail[1]}), ck({}, "stop")]
    return out


def answer(stream, text="RESCUED"):
    return (sse_resp([ck({"role": "assistant"}), ck({"content": text}), ck({}, "stop")]) if stream
            else json_resp(content=text, finish="stop"))


@pytest.mark.parametrize("engine", ["fast", "fast-mx"])
def test_vllm_upstream_never_gets_a_budget_key(mock, engine):
    mock.reset(); s = Sidecar(mock, engine=engine)
    try:
        mock.script("v1", [answer(False)])
        bodies = [freq(), freq(reasoning_effort="low"), freq(reasoning_effort="medium"), freq(reasoning_effort="xhigh", max_tokens=16384),
                  freq(thinking_budget_tokens=512), freq(reasoning_budget_tokens=512), freq(thinking_token_budget=512),
                  freq(thinking_token_budget="512"), dict(freq(thinking_token_budget=512), model="qwen-local"),
                  freq(reasoning_effort="none"), freq(enable_thinking=False), freq(max_tokens=1000)]
        for b in bodies:
            assert s.chat(b, "v1")["status"] == 200
        sent = [q["json"] for q in mock.chat_requests()]
        assert len(sent) == len(bodies)
        for b, j in zip(bodies, sent):
            assert not set(BUDGET_KEYS) & set(j), (b, j)
        assert sent[0]["chat_template_kwargs"]["reasoning_effort"] == "low", "llm-local/fast profile default survives"
        assert sent[2]["chat_template_kwargs"]["reasoning_effort"] == "medium"
        for j in sent[-3:]:                                     # off -> passed straight through, sidecar does not cap or re-stream
            assert j["chat_template_kwargs"]["enable_thinking"] is False and j.get("stream") is not True
    finally:
        s.stop()


def test_q6_still_uses_the_upstream_key(mock):
    mock.reset(); s = Sidecar(mock, engine="q6")
    try:
        mock.script("q", [answer(False)])
        s.chat(freq(reasoning_effort="low"), "q")
        j = mock.chat_requests()[-1]["json"]
        assert j["thinking_budget_tokens"] == 1024 and not j.get("stream") and "stream_options" not in j
    finally:
        s.stop()


@pytest.mark.parametrize("usage", [True, False])
@pytest.mark.parametrize("stream", [True, False])
def test_vllm_over_budget_is_cut_and_rescued(fast, mock, stream, usage):
    mock.script("cap", [dict(sse_resp(think_chunks(usage=usage)), delay=0.005), answer(stream)])
    r = fast.chat(freq(stream=stream, thinking_budget_tokens=64), "cap")
    assert r["status"] == 200 and r["content"] == "RESCUED" and r["finish"] == "stop"
    assert "r0000" in r["reasoning"] and "r0100" not in r["reasoning"] and "LATE" not in r["raw"].decode()
    assert len(r["reasoning"]) <= (64 + 16) * 4
    if usage:
        assert r["reasoning"].count("step by step") == 8, "cut exactly at 64 tokens (8 per chunk)"
    first, second = [q["json"] for q in mock.chat_requests()]
    assert first["stream"] is True and first["stream_options"]["continuous_usage_stats"] is True
    assert bool(second.get("stream")) is stream and "continuous_usage_stats" not in (second.get("stream_options") or {})
    for j in (first, second):
        assert not set(BUDGET_KEYS) & set(j)
    assert second["chat_template_kwargs"]["enable_thinking"] is False
    assert len(second["messages"][-1]["content"]) < 1100 and "[SIDECAR_BUDGET_RESCUE]" in second["messages"][-1]["content"]
    for _ in range(100):
        if "cap" in mock.aborted: break
        time.sleep(0.02)
    assert "cap" in mock.aborted, "the runaway upstream stream must be closed"
    log = fast.last_log()
    assert "reasoning_budget_capped" in log["rescue_event"] and "empty_content_rescue" in log["rescue_event"]
    assert log["think_cap"]["budget"] == 64 and log["think_cap"]["measured_by"] == ("usage" if usage else "estimate")
    st, b = fast.get("/api/alerts", fast.trace_port)
    assert "REASONING_EXHAUSTED_CONTENT" in [a["kind"] for a in json.loads(b)["alerts"]]
    if stream:
        assert all("usage" not in c or not c.get("choices") for c in r["chunks"]), "per-chunk usage must not leak"


@pytest.mark.parametrize("effort", [None, "low", "medium", "xhigh"])
def test_vllm_effort_levels_and_profile_default_are_capped(fast, mock, effort):
    mock.script("eff", [sse_resp(think_chunks(n=900, per=8)), answer(False)])
    kw = {"reasoning_effort": effort} if effort else {}
    r = fast.chat(freq(max_tokens=16384, **kw), "eff")
    assert r["content"] == "RESCUED"
    assert fast.last_log()["think_cap"]["budget"] == {None: 1024, "low": 1024, "medium": 2048, "xhigh": 6144}[effort]


@pytest.mark.parametrize("stream", [True, False])
def test_vllm_under_budget_is_untouched(fast, mock, stream):
    chunks = think_chunks(n=4, tail=("content", "PLAIN ANSWER"))
    chunks.append({"id": "cmpl-1", "object": "chat.completion.chunk", "choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 40, "total_tokens": 50}})
    mock.script("u", [sse_resp(chunks)])
    r = fast.chat(freq(stream=stream, reasoning_effort="low"), "u")
    assert r["status"] == 200 and r["content"] == "PLAIN ANSWER" and r["finish"] == "stop" and r["reasoning"].count("step") == 8
    assert len(mock.chat_requests()) == 1 and not fast.last_log().get("rescue_event")
    if not stream:
        assert r["json"]["object"] == "chat.completion" and r["json"]["usage"]["completion_tokens"] == 40


def test_vllm_nonstream_tool_call_through_internal_stream(fast, mock):
    mock.script("tc", [sse_resp(GOOD_CALL)])
    r = fast.chat(freq(tools=TOOLS, reasoning_effort="low"), "tc")
    assert r["finish"] == "tool_calls" and r["json"]["choices"][0]["message"]["content"] is None
    assert json.loads(r["tool_calls"][0]["arguments"]) == {"path": "a.py", "content": "x"}


@pytest.mark.parametrize("stream", [True, False])
def test_vllm_content_already_started_is_never_cut(fast, mock, stream):
    chunks = [ck({"role": "assistant"}), ck({"reasoning_content": "hmm"}), ck({"content": "A"})]
    chunks += [ck({"content": "x" * 40}, usage={"completion_tokens": 100 * (i + 1)}) for i in range(20)] + [ck({}, "stop")]
    mock.script("long", [sse_resp(chunks)])
    r = fast.chat(freq(stream=stream, thinking_budget_tokens=64), "long")
    assert r["content"] == "A" + "x" * 800 and len(mock.chat_requests()) == 1


@pytest.mark.parametrize("second", ["empty", "http500"])
@pytest.mark.parametrize("stream", [True, False])
def test_vllm_failed_rescue_still_answers(fast, mock, stream, second):
    bad = (answer(stream, "") if second == "empty" else {"kind": "status", "status": 500, "body": {"error": {"message": "boom"}}})
    mock.script("f", [sse_resp(think_chunks()), bad])
    r = fast.chat(freq(stream=stream, thinking_budget_tokens=64), "f")
    assert r["status"] == 200 and r["content"].startswith("[sidecar]") and r["finish"] == "stop"
    assert len(mock.chat_requests()) == 2


def test_vllm_cap_after_tool_retry_still_rescues(fast, mock):
    mock.script("tr", [sse_resp(case3_stream()), sse_resp(think_chunks(n=300)), answer(True)])
    r = fast.chat(freq(stream=True, tools=TOOLS, reasoning_effort="medium", max_tokens=8192), "tr")
    assert r["status"] == 200 and r["content"] == "RESCUED" and len(mock.chat_requests()) == 3
    assert fast.last_log()["think_cap"]["budget"] == 1024
