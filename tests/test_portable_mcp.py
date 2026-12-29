"""Real stdio transports and owned fixtures for portable state and inline files."""

import asyncio
import base64
import copy
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.sync_api import sync_playwright


@pytest.mark.browser
@pytest.mark.parametrize("backend", ["python", "native"])
def test_portable_state_files(backend):
    uploaded = []
    payload = b"portable\x00file\xffcontents"
    limit = 2 * 1024 * 1024

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/blocked":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                self.end_headers()
                return
            self.send_response(200)
            if self.path in {"/file", "/large", "/boundary"}:
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header(
                    "Content-Disposition", 'attachment; filename="owned.bin"'
                )
                self.end_headers()
                self.wfile.write(
                    b"x" * (limit + 1 if self.path == "/large" else limit)
                    if self.path != "/file"
                    else payload
                )
                return
            self.send_header("Content-Type", "text/html")
            if self.path == "/seed":
                self.send_header(
                    "Set-Cookie", "owned=private-cookie; Path=/; HttpOnly; SameSite=Lax"
                )
                self.send_header(
                    "Set-Cookie", "other_path=excluded; Path=/elsewhere; HttpOnly"
                )
            self.end_headers()
            self.wfile.write(b"""<h1>Portable fixture</h1><label>File<input type="file" id="file"></label>
                <button onclick="fetch('/upload',{method:'POST',body:document.querySelector('#file').files[0]})">Send</button>
                <button onclick="const f=new FormData();f.append('file',document.querySelector('#file').files[0]);fetch('/multipart',{method:'POST',body:f})">Multipart</button>
                <button>Other</button>""")

        def do_POST(self):
            uploaded.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    environment = {
        **os.environ,
        "AEROBROWSE_ENABLE_SENSITIVE_TOOLS": "1",
        "AEROBROWSE_ALLOW_NETWORKS": "127.0.0.1/32",
        "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
        "AEROBROWSE_SESSION_TASKS": "256",
    }
    if backend == "native":
        binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
        assert binary, "Native binary required"
        with sync_playwright() as pw:
            environment["AEROBROWSE_CHROMIUM"] = pw.chromium.executable_path
        command, args = binary, ["native-mcp"]
    else:
        command, args = sys.executable, ["-m", "aerobrowse.mcp_server"]
    parameters = StdioServerParameters(command=command, args=args, env=environment)

    async def run():
        async with (
            stdio_client(parameters) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()

            async def call(tool, **arguments):
                reply = await client.call_tool("browser_" + tool, arguments)
                return reply.structuredContent

            page = await call("navigate", url=origin + "/seed", force_js=True)
            assert page["success"], page
            sid = page["session_id"]
            configured = await call(
                "authorization",
                session_id=sid,
                origin=origin,
                value="Bearer broker-only-secret",
            )
            assert configured["success"], configured
            for area in ["local", "session"]:
                result = await call(
                    "storage",
                    session_id=sid,
                    area=area,
                    action="set",
                    key="portable-key",
                    value=area + "-secret",
                )
                assert result["success"], result
            exported = await call("session_state", session_id=sid)
            assert exported["success"], exported
            state = exported["state"]
            assert state["local"] == {"portable-key": "local-secret"}
            assert state["session"] == {"portable-key": "session-secret"}
            assert state["cookies"][0]["httpOnly"]
            assert "private-cookie" in str(state)
            assert "broker-only-secret" not in str(state)
            assert len(state["cookies"]) == 1
            invalid = copy.deepcopy(state)
            invalid["local"]["large"] = "x" * limit
            denied = await call(
                "session_state", session_id=sid, action="import", state=invalid
            )
            assert not denied["success"], denied
            invalid = copy.deepcopy(state)
            invalid["origin"] = origin + "/wrong"
            denied = await call(
                "session_state", session_id=sid, action="import", state=invalid
            )
            assert not denied["success"], denied
            invalid = copy.deepcopy(state)
            invalid["cookies"][0]["domain"] = "elsewhere.example"
            denied = await call(
                "session_state", session_id=sid, action="import", state=invalid
            )
            assert not denied["success"], denied

            # Persist in caller memory across destruction, then restore to a fresh browser.
            await call("close", session_id=sid)
            page = await call("navigate", url=origin + "/blank", force_js=True)
            sid = page["session_id"]
            empty = await call("session_state", session_id=sid)
            assert empty["state"]["cookies"] == [] and empty["state"]["local"] == {}, (
                empty
            )
            restored = await call(
                "session_state", session_id=sid, action="import", state=state
            )
            assert restored["success"], restored
            roundtrip = await call("session_state", session_id=sid)
            assert roundtrip["state"] == state, roundtrip
            large_state = copy.deepcopy(state)
            large_state["local"]["large"] = '漢字\\"' * 100000
            serialized = json.dumps(
                large_state, ensure_ascii=False, separators=(",", ":")
            ).encode()
            large_state["local"]["large"] += "x" * (limit - len(serialized))
            assert (
                len(
                    json.dumps(
                        large_state, ensure_ascii=False, separators=(",", ":")
                    ).encode()
                )
                == limit
            )
            restored = await call(
                "session_state", session_id=sid, action="import", state=large_state
            )
            assert restored["success"], restored.get("error")
            roundtrip = await call("session_state", session_id=sid)
            assert roundtrip["success"] and roundtrip["state"] == large_state
            assert (
                await call(
                    "session_state", session_id=sid, action="import", state=state
                )
            )["success"]
            await call("navigate", session_id=sid, url=origin + "/elsewhere")
            imported = await call("session_state", session_id=sid)
            assert imported["state"]["cookies"] == state["cookies"], imported
            page = await call("snapshot", session_id=sid)
            target = next(a for a in page["actions"] if a["input_type"] == "file")
            upload_args = {
                "session_id": sid,
                "action_id": target["id"],
                "generation": page["generation"],
                "name": "owned.bin",
                "data": base64.b64encode(payload).decode(),
            }
            oversized = await call(
                "upload",
                **{
                    **upload_args,
                    "data": base64.b64encode(b"x" * (limit + 1)).decode(),
                },
            )
            assert not oversized["success"], oversized
            for update in [{"name": "../host.txt"}, {"data": "not base64"}]:
                denied = await call("upload", **{**upload_args, **update})
                assert not denied["success"], denied
            page = await call("upload", **upload_args)
            assert page["success"], page
            stale = await call("upload", **upload_args)
            assert not stale["success"], stale
            send = next(a for a in page["actions"] if a["label"] == "Send")
            clicked = await call(
                "click",
                session_id=sid,
                action_id=send["id"],
                generation=page["generation"],
            )
            assert clicked["success"], clicked
            for _ in range(20):
                if uploaded:
                    break
                await asyncio.sleep(0.05)
                await call("snapshot", session_id=sid)
            assert uploaded == [payload], uploaded
            page = await call("snapshot", session_id=sid)
            send = next(a for a in page["actions"] if a["label"] == "Multipart")
            clicked = await call(
                "click",
                session_id=sid,
                action_id=send["id"],
                generation=page["generation"],
            )
            assert clicked["success"], clicked
            for _ in range(20):
                if len(uploaded) == 2:
                    break
                await asyncio.sleep(0.05)
                await call("snapshot", session_id=sid)
            assert (
                len(uploaded) == 2
                and payload in uploaded[1]
                and b'filename="owned.bin"' in uploaded[1]
            ), uploaded
            page = await call("snapshot", session_id=sid)
            target = next(a for a in page["actions"] if a["input_type"] == "file")
            page = await call(
                "upload",
                **{
                    **upload_args,
                    "action_id": target["id"],
                    "generation": page["generation"],
                    "data": base64.b64encode(b"x" * limit).decode(),
                },
            )
            assert page["success"], page
            send = next(a for a in page["actions"] if a["label"] == "Multipart")
            assert (
                await call(
                    "click",
                    session_id=sid,
                    action_id=send["id"],
                    generation=page["generation"],
                )
            )["success"]
            for _ in range(40):
                if len(uploaded) == 3:
                    break
                await asyncio.sleep(0.05)
                await call("snapshot", session_id=sid)
            assert len(uploaded) == 3 and b"x" * limit in uploaded[2]
            for suffix, size in [("/file", len(payload)), ("/boundary", limit)]:
                downloaded = await call("download", session_id=sid, url=origin + suffix)
                assert downloaded["success"], downloaded
                assert downloaded["size"] == size
                assert base64.b64decode(downloaded["data"]) == (
                    payload if suffix == "/file" else b"x" * size
                )
            for url in [
                origin + "/large",
                origin + "/blocked",
                "http://127.0.0.1:1/file",
                "file:///etc/passwd",
            ]:
                denied = await call("download", session_id=sid, url=url)
                assert not denied["success"], denied
            recovered = await call("download", session_id=sid, url=origin + "/file")
            assert recovered["success"], recovered
            async with (
                stdio_client(parameters) as (r2, w2),
                ClientSession(r2, w2) as other,
            ):
                await other.initialize()
                for name, args in [
                    ("session_state", {}),
                    ("download", {"url": origin + "/file"}),
                    (
                        "upload",
                        {"action_id": target["id"], "name": "owned.bin", "data": ""},
                    ),
                ]:
                    reply = (
                        await other.call_tool(
                            "browser_" + name, {"session_id": sid, **args}
                        )
                    ).structuredContent
                    assert reply["error"]["code"] == "SESSION_NOT_FOUND", reply
            await call("close", session_id=sid)

    try:
        asyncio.run(run())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
