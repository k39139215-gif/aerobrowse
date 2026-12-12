"""Chunked transfers through real SDK workers and both owned MCP transports."""

import asyncio
import base64
import hashlib
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.sync_api import sync_playwright

from aerobrowse import AeroBrowser
from aerobrowse.security import NetworkPolicy

FILE_BYTES = bytes(range(256)) * (16 * 4096)
CHUNK_BYTES = 256 * 1024


@pytest.fixture
def transfer_site():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/range"):
                total = (
                    1024 * 1024 * 1024
                    if self.path == "/range-cap"
                    else 20 * 1024 * 1024 + 37
                )
                match = re.fullmatch(
                    r"bytes=(\d+)-(\d+)", self.headers.get("Range", "")
                )
                if not match:
                    self.send_error(400)
                    return
                first, last = map(int, match.groups())
                last = min(last, total - 1)
                changed = self.path == "/range-changed" and first > 0
                received.append(("range", first, last, self.headers.get("If-Range")))
                self.send_response(200 if self.path == "/range-ignored" else 206)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Range", f"bytes {first}-{last}/{total}")
                self.send_header("ETag", '"changed"' if changed else '"stable-file"')
                data = bytes(i % 251 for i in range(first, last + 1))
                if self.path == "/range-short":
                    data = data[:-1]
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if self.path == "/blocked":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                self.end_headers()
                return
            self.send_response(200)
            if self.path in {"/file", "/too-large"}:
                data = FILE_BYTES + (b"x" if self.path == "/too-large" else b"")
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"""<label>File<input type="file" id="file"></label>
                <button onclick="const f=new FormData();f.append('file',document.querySelector('#file').files[0]);fetch('/upload',{method:'POST',body:f})">Send</button>""")

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append(body)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", received
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.browser
@pytest.mark.parametrize("backend", ["python", "native"])
def test_chunked_mcp_files(backend, transfer_site):
    origin, received = transfer_site
    environment = {
        **os.environ,
        "AEROBROWSE_ALLOW_NETWORKS": "127.0.0.1/32",
        "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
    }
    if backend == "native":
        command, args = os.environ["AEROBROWSE_NATIVE_BINARY"], ["native-mcp"]
        with sync_playwright() as pw:
            environment["AEROBROWSE_CHROMIUM"] = pw.chromium.executable_path
    else:
        command, args = sys.executable, ["-m", "aerobrowse.mcp_server"]
    parameters = StdioServerParameters(command=command, args=args, env=environment)

    async def run():
        async with (
            stdio_client(parameters) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()

            async def call(tool, **kwargs):
                response = await client.call_tool("browser_" + tool, kwargs)
                assert response.structuredContent is not None, response
                return response.structuredContent

            page = await call("navigate", url=origin, force_js=True)
            assert page["success"], page
            sid = page["session_id"]

            async def transfer(action, **kwargs):
                return await call("transfer", session_id=sid, action=action, **kwargs)

            started = await transfer(
                "upload_begin", name="chunked.bin", size=len(FILE_BYTES)
            )
            assert started["success"], started
            tid = started["transfer_id"]
            assert not (await transfer("upload_begin", name="other", size=1))["success"]
            assert not (
                await transfer(
                    "upload_finish",
                    transfer_id=tid,
                    action_id=page["actions"][0]["id"],
                    generation=page["generation"],
                )
            )["success"]
            assert not (
                await transfer("upload_chunk", transfer_id=tid, offset=1, data="eA==")
            )["success"]
            assert not (
                await transfer("upload_chunk", transfer_id=tid, data="not base64")
            )["success"]
            assert not (
                await transfer(
                    "upload_chunk",
                    transfer_id=tid,
                    data=base64.b64encode(b"x" * (CHUNK_BYTES + 1)).decode(),
                )
            )["success"]
            for offset in range(0, len(FILE_BYTES), CHUNK_BYTES):
                encoded = base64.b64encode(
                    FILE_BYTES[offset : offset + CHUNK_BYTES]
                ).decode()
                added = await transfer(
                    "upload_chunk", transfer_id=tid, offset=offset, data=encoded
                )
                assert added["success"] and added["offset"] == offset + CHUNK_BYTES, (
                    added
                )
                if offset == 0:
                    retry = await transfer(
                        "upload_chunk", transfer_id=tid, offset=offset, data=encoded
                    )
                    assert retry["success"] and retry["offset"] == CHUNK_BYTES, retry
            target = next(a for a in page["actions"] if a["input_type"] == "file")
            assert not (
                await transfer(
                    "upload_finish",
                    transfer_id=tid,
                    action_id=target["id"],
                    generation="0" * 32,
                )
            )["success"]
            page = await transfer(
                "upload_finish",
                transfer_id=tid,
                action_id=target["id"],
                generation=page["generation"],
            )
            assert page["success"], page
            send = next(a for a in page["actions"] if a["label"] == "Send")
            sent = await call(
                "click",
                session_id=sid,
                action_id=send["id"],
                generation=page["generation"],
            )
            assert sent["success"], sent
            for _ in range(60):
                if received:
                    break
                await asyncio.sleep(0.05)
                await call("snapshot", session_id=sid)
            assert len(received) == 1 and FILE_BYTES in received[0], (
                f"Multipart bytes were not delivered: {await call('network_requests', session_id=sid)}"
            )
            started = await transfer("download_begin", url=origin + "/file")
            assert started["success"] and started["size"] == len(FILE_BYTES), started
            tid = started["transfer_id"]
            output = bytearray()
            while len(output) < len(FILE_BYTES):
                chunk = await transfer(
                    "download_chunk", transfer_id=tid, offset=len(output)
                )
                assert chunk["success"], chunk
                data = base64.b64decode(chunk["data"], validate=True)
                assert 0 < len(data) <= CHUNK_BYTES
                output.extend(data)
                assert chunk["offset"] == len(output)
            assert (
                chunk["done"]
                and hashlib.sha256(output).digest()
                == hashlib.sha256(FILE_BYTES).digest()
            )
            repeated = await transfer("download_chunk", transfer_id=tid, offset=0)
            assert (
                repeated["success"]
                and base64.b64decode(repeated["data"]) == FILE_BYTES[:CHUNK_BYTES]
            )
            assert (await transfer("cancel", transfer_id=tid))["success"]
            assert (await transfer("cancel", transfer_id=tid))["success"]
            assert not (await transfer("download_chunk", transfer_id=tid))["success"]
            for url in [
                origin + "/too-large",
                origin + "/blocked",
                "file:///etc/passwd",
                "http://127.0.0.1:1/file",
            ]:
                rejected = await transfer("download_begin", url=url)
                assert not rejected["success"], rejected
            assert not (await transfer("upload_begin", name="../host", size=1))[
                "success"
            ]
            assert not (
                await transfer(
                    "upload_begin", name="huge.bin", size=len(FILE_BYTES) + 1
                )
            )["success"]
            started = await transfer("upload_begin", name="navigation.bin", size=1)
            assert started["success"], started
            tid = started["transfer_id"]
            await call("navigate", session_id=sid, url=origin + "/next")
            assert not (await transfer("upload_chunk", transfer_id=tid, data="eA=="))[
                "success"
            ]
            # A different MCP client never owns the session or its staged handles.
            async with (
                stdio_client(parameters) as (r2, w2),
                ClientSession(r2, w2) as other,
            ):
                await other.initialize()
                denied = await other.call_tool(
                    "browser_transfer",
                    {"session_id": sid, "action": "cancel", "transfer_id": tid},
                )
                assert denied.structuredContent["error"]["code"] == "SESSION_NOT_FOUND"
            await call("close", session_id=sid)

    asyncio.run(run())


@pytest.mark.browser
def test_chunked_sdk_worker(transfer_site):
    origin, _ = transfer_site
    with AeroBrowser(
        default_mode="fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        assert browser.fetch(origin)["success"]
        started = browser.transfer("upload_begin", name="sdk.bin", size=3 * 1024 * 1024)
        assert started["success"], started
        tid = started["transfer_id"]
        for offset in range(0, 3 * 1024 * 1024, CHUNK_BYTES):
            result = browser.transfer(
                "upload_chunk",
                transfer_id=tid,
                offset=offset,
                data=base64.b64encode(
                    FILE_BYTES[offset : offset + CHUNK_BYTES]
                ).decode(),
            )
            assert result["success"], result
        # Snapshot refresh preserves the staged bytes while requiring current action IDs.
        page = browser.snapshot()
        target = next(a for a in page["actions"] if a["input_type"] == "file")
        result = browser.transfer(
            "upload_finish",
            transfer_id=tid,
            action_id=target["id"],
            generation=page["generation"],
        )
        assert result["success"], result
        started = browser.transfer("download_begin", url=origin + "/file")
        assert started["success"], started
        chunk = browser.transfer(
            "download_chunk", transfer_id=started["transfer_id"], offset=0
        )
        assert base64.b64decode(chunk["data"]) == FILE_BYTES[:CHUNK_BYTES]
        assert browser.transfer("cancel", transfer_id=started["transfer_id"])["success"]


@pytest.mark.browser
@pytest.mark.parametrize("backend", ["python", "native"])
def test_large_range_download_mcp(backend, transfer_site):
    origin, received = transfer_site
    environment = {
        **os.environ,
        "AEROBROWSE_ALLOW_NETWORKS": "127.0.0.1/32",
        "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
    }
    if backend == "native":
        command, args = os.environ["AEROBROWSE_NATIVE_BINARY"], ["native-mcp"]
        with sync_playwright() as pw:
            environment["AEROBROWSE_CHROMIUM"] = pw.chromium.executable_path
    else:
        command, args = sys.executable, ["-m", "aerobrowse.mcp_server"]

    async def run():
        async with (
            stdio_client(
                StdioServerParameters(command=command, args=args, env=environment)
            ) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()

            async def call(tool, **kwargs):
                response = await client.call_tool("browser_" + tool, kwargs)
                assert response.structuredContent is not None, response
                return response.structuredContent

            page = await call("navigate", url=origin, force_js=True)
            assert page["success"], page
            sid = page["session_id"]

            async def transfer(action, **kwargs):
                return await call("transfer", session_id=sid, action=action, **kwargs)

            start = await transfer("download_stream_begin", url=origin + "/range")
            assert start["success"], start
            size, tid = start["size"], start["transfer_id"]
            assert size == 20 * 1024 * 1024 + 37
            digest, expected = hashlib.sha256(), hashlib.sha256()
            for offset in range(0, size, CHUNK_BYTES):
                result = await transfer(
                    "download_chunk", transfer_id=tid, offset=offset
                )
                assert result["success"], result
                data = base64.b64decode(result["data"], validate=True)
                digest.update(data)
                expected.update(
                    bytes(
                        i % 251 for i in range(offset, min(size, offset + CHUNK_BYTES))
                    )
                )
                assert len(data) <= CHUNK_BYTES
                assert result["offset"] == offset + len(data)
                assert result["done"] == (offset + len(data) == size)
            assert digest.digest() == expected.digest()
            # A prior offset can be retried without accumulating a full-file cache.
            result = await transfer("download_chunk", transfer_id=tid, offset=0)
            assert base64.b64decode(result["data"]) == bytes(
                i % 251 for i in range(CHUNK_BYTES)
            )
            await transfer("cancel", transfer_id=tid)
            maximum = await transfer("download_stream_begin", url=origin + "/range-cap")
            assert maximum["success"] and maximum["size"] == 1024 * 1024 * 1024
            assert received[-1][1:3] == (0, CHUNK_BYTES - 1)
            await transfer("cancel", transfer_id=maximum["transfer_id"])
            requests = [entry for entry in received if isinstance(entry, tuple)]
            assert all(
                last - first + 1 <= CHUNK_BYTES for _, first, last, _ in requests
            )
            assert all(
                etag == '"stable-file"' for _, first, _, etag in requests if first > 0
            )
            for path in ["/range-ignored", "/range-short"]:
                result = await transfer("download_stream_begin", url=origin + path)
                assert not result["success"], result
            start = await transfer(
                "download_stream_begin", url=origin + "/range-changed"
            )
            assert start["success"], start
            result = await transfer(
                "download_chunk", transfer_id=start["transfer_id"], offset=CHUNK_BYTES
            )
            assert not result["success"], result
            result = await transfer(
                "download_chunk", transfer_id=start["transfer_id"], offset=0
            )
            assert not result["success"], result
            await call("close", session_id=sid)

    asyncio.run(run())


@pytest.mark.browser
def test_partial_empty_and_expired_transfer(transfer_site):
    from aerobrowse.actions import ActionContext
    from aerobrowse.errors import AeroError
    from aerobrowse.fidelity import FidelityEngine

    origin, _ = transfer_site
    engine = FidelityEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    try:
        page = engine.navigate(origin)
        assert page["success"], page
        empty = engine.transfer("upload_begin", name="empty.bin", size=0)
        target = next(a for a in page["actions"] if a["input_type"] == "file")
        page = engine.transfer(
            "upload_finish",
            transfer_id=empty["transfer_id"],
            action_id=target["id"],
            generation=page["generation"],
        )
        assert page["success"], page
        started = engine.transfer(
            "upload_begin", name="partial.bin", size=CHUNK_BYTES + 3
        )
        tid = started["transfer_id"]
        assert (
            engine.transfer(
                "upload_chunk",
                transfer_id=tid,
                data=base64.b64encode(FILE_BYTES[:CHUNK_BYTES]).decode(),
            )["offset"]
            == CHUNK_BYTES
        )
        assert (
            engine.transfer(
                "upload_chunk", transfer_id=tid, offset=CHUNK_BYTES, data="YWJj"
            )["offset"]
            == CHUNK_BYTES + 3
        )
        engine.current_page.evaluate(
            "document.body.appendChild(document.createElement('p'))"
        )
        target = next(a for a in page["actions"] if a["input_type"] == "file")
        with pytest.raises(AeroError) as stale:
            engine.transfer(
                "upload_finish",
                transfer_id=tid,
                action_id=target["id"],
                generation=page["generation"],
            )
        assert stale.value.code == "STALE_ACTION_ID"
        context = ActionContext(engine.current_page, install_actions=False)
        try:
            context._evaluate("globalThis.__aeroTransfer.updated -= 60001; true")
        finally:
            context.close()
        with pytest.raises(AeroError) as expired:
            engine.transfer(
                "upload_finish",
                transfer_id=tid,
                action_id=page["actions"][0]["id"],
                generation=page["generation"],
            )
        assert expired.value.code == "TRANSFER_NOT_FOUND"
        started = engine.transfer("upload_begin", name="cancel.bin", size=1)
        assert engine.transfer("cancel", transfer_id=started["transfer_id"])["success"]
        context = ActionContext(engine.current_page, install_actions=False)
        try:
            assert context._evaluate("globalThis.__aeroTransfer === undefined")
        finally:
            context.close()
    finally:
        engine.close()
