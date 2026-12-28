"""Owned service-worker registration, interception and mediated worker egress."""

import asyncio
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
def test_service_worker_broker(backend):
    received = []
    forbidden = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append(self.path)
            self.send_response(200)
            self.send_header(
                "Content-Type",
                "application/javascript" if self.path == "/sw.js" else "text/html",
            )
            self.end_headers()
            if self.path == "/sw.js":
                self.wfile.write(b"""self.addEventListener('install',e=>e.waitUntil(self.skipWaiting()));
                self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
                self.addEventListener('fetch',e=>{if(new URL(e.request.url).pathname==='/virtual')e.respondWith(new Response('worker-response'));});
                self.addEventListener('message',e=>{fetch(e.data).then(r=>r.text()).then(t=>e.source.postMessage(t)).catch(()=>e.source.postMessage('blocked'));});""")
            elif self.path == "/worker-network":
                self.wfile.write(b"broker-response")
            else:
                self.wfile.write(b"<h1>Worker fixture</h1>")

        def log_message(self, *args):
            pass

    class Canary(BaseHTTPRequestHandler):
        def do_GET(self):
            forbidden.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"canary")

        def log_message(self, *args):
            pass

    canary = ThreadingHTTPServer(("127.0.0.2", 0), Canary)
    canary_thread = Thread(target=canary.serve_forever, daemon=True)
    canary_thread.start()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    environment = {
        **os.environ,
        "AEROBROWSE_MCP_SENSITIVE_TOOLS": "1",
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
            ) as (r, w),
            ClientSession(r, w) as client,
        ):
            await client.initialize()
            reply = await client.call_tool(
                "browser_navigate", {"url": origin, "force_js": True}
            )
            page = reply.structuredContent
            assert page["success"], page
            sid = page["session_id"]

            async def evaluate(expression):
                result = (
                    await client.call_tool(
                        "browser_evaluate",
                        {
                            "session_id": sid,
                            "expression": "(()=>{" + expression + ";return true;})()"
                            if ";" in expression
                            else expression,
                        },
                    )
                ).structuredContent
                assert result["success"], result
                return result["value"]

            async def wait(expression):
                for _ in range(80):
                    value = await evaluate(expression)
                    if value:
                        return value
                    await asyncio.sleep(0.05)
                raise AssertionError(
                    await evaluate(
                        "({registered:globalThis.registered,error:globalThis.error,controller:!!navigator.serviceWorker.controller,reply:globalThis.reply,virtual:globalThis.virtual})"
                    )
                )

            await evaluate(
                "navigator.serviceWorker.register('/sw.js').then(()=>globalThis.registered=true).catch(e=>globalThis.error=e.message); true"
            )
            await wait("!!globalThis.registered")
            await wait("!!navigator.serviceWorker.controller")
            await evaluate(
                "fetch('/virtual').then(r=>r.text()).then(t=>globalThis.virtual=t);true"
            )
            assert await wait("globalThis.virtual||null") == "worker-response"
            await evaluate(
                "navigator.serviceWorker.onmessage=e=>globalThis.reply=e.data; navigator.serviceWorker.controller.postMessage('/worker-network');true"
            )
            assert await wait("globalThis.reply||null") == "broker-response"
            assert "/worker-network" in received
            import urllib.request

            def positive_control():
                with urllib.request.urlopen(
                    f"http://127.0.0.2:{canary.server_port}/positive-control", timeout=2
                ) as response:
                    assert response.status == 200

            await asyncio.to_thread(positive_control)
            forbidden.clear()
            await evaluate(
                f"globalThis.reply=null; navigator.serviceWorker.controller.postMessage('http://127.0.0.2:{canary.server_port}/secret');true"
            )
            assert await wait("globalThis.reply||null") == "blocked"
            assert forbidden == []
            await client.call_tool("browser_close", {"session_id": sid})

    try:
        asyncio.run(run())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        canary.shutdown()
        canary.server_close()
        canary_thread.join(timeout=2)


@pytest.mark.browser
@pytest.mark.parametrize("backend", ["python", "native"])
def test_websocket_broker(backend):
    import json

    from websockets.sync.server import serve

    seen = []
    handshake_headers = []
    closed_connections = []

    def echo(connection):
        seen.append(connection.request.path)
        handshake_headers.append(connection.request.headers)
        try:
            for value in connection:
                connection.send(value)
        finally:
            closed_connections.append(connection.request.path)

    def process_request(connection, request):
        if request.headers.get("Upgrade", "").lower() != "websocket":
            return connection.respond(200, "<h1>WebSocket fixture</h1>")

    websocket = serve(echo, "127.0.0.1", 0, process_request=process_request)
    websocket_thread = Thread(target=websocket.serve_forever, daemon=True)
    websocket_thread.start()
    port = websocket.socket.getsockname()[1]
    chromium = None
    if backend == "native":
        with sync_playwright() as playwright:
            chromium = playwright.chromium.executable_path

    async def run():
        env = {
            **os.environ,
            "AEROBROWSE_MCP_SENSITIVE_TOOLS": "1",
            "AEROBROWSE_ALLOW_NETWORKS": "127.0.0.1/32",
        }
        command, arguments = sys.executable, ["-m", "aerobrowse.mcp_server"]
        if backend == "native":
            command, arguments = os.environ["AEROBROWSE_NATIVE_BINARY"], ["native-mcp"]
            env["AEROBROWSE_NATIVE_ALLOW_NETWORKS"] = "127.0.0.1/32"
            env["AEROBROWSE_CHROMIUM"] = chromium
        async with (
            stdio_client(
                StdioServerParameters(
                    command=command,
                    args=arguments,
                    env=env,
                )
            ) as (r, w),
            ClientSession(r, w) as client,
        ):
            await client.initialize()
            page = (
                await client.call_tool(
                    "browser_navigate",
                    {"url": f"http://127.0.0.1:{port}", "force_js": True},
                )
            ).structuredContent
            assert page["success"], page
            sid = page["session_id"]

            async def evaluate(expression):
                reply = (
                    await client.call_tool(
                        "browser_evaluate",
                        {"session_id": sid, "expression": expression},
                    )
                ).structuredContent
                assert reply["success"], reply
                return reply["value"]

            cookie = (
                await client.call_tool(
                    "browser_cookies",
                    {
                        "session_id": sid,
                        "action": "set",
                        "name": "session",
                        "value": "socket-secret",
                    },
                )
            ).structuredContent
            assert cookie["success"], cookie
            auth = (
                await client.call_tool(
                    "browser_authorization",
                    {
                        "session_id": sid,
                        "origin": f"http://127.0.0.1:{port}",
                        "value": "Bearer socket-secret",
                    },
                )
            ).structuredContent
            assert auth["success"], auth
            await evaluate(
                "(()=>{globalThis.socket=new WebSocket("
                + json.dumps(f"ws://127.0.0.1:{port}/echo")
                + "); socket.onopen=()=>socket.send('hello');socket.onmessage=e=>globalThis.reply=e.data;return true})()"
            )
            for _ in range(80):
                if await evaluate("globalThis.reply||null") == "hello":
                    break
                await asyncio.sleep(0.05)
            assert await evaluate("globalThis.reply||null") == "hello"
            assert seen == ["/echo"]
            assert handshake_headers[0]["Cookie"] == "session=socket-secret"
            assert handshake_headers[0]["Authorization"] == "Bearer socket-secret"
            assert handshake_headers[0]["Origin"] == f"http://127.0.0.1:{port}"
            await evaluate(
                "(()=>{globalThis.binary=null;socket.binaryType='arraybuffer';socket.onmessage=e=>globalThis.binary=Array.from(new Uint8Array(e.data));socket.send(new Uint8Array([0,128,255]));return true})()"
            )
            for _ in range(80):
                if await evaluate("globalThis.binary||null") is not None:
                    break
                await asyncio.sleep(0.05)
            assert await evaluate("globalThis.binary||null") == [0, 128, 255]
            await evaluate(
                "(()=>{socket.close();globalThis.denied=new WebSocket('ws://169.254.169.254/secret');denied.onclose=()=>globalThis.deniedClosed=true;return true})()"
            )
            for _ in range(80):
                if await evaluate("!!globalThis.deniedClosed"):
                    break
                await asyncio.sleep(0.05)
            assert await evaluate("!!globalThis.deniedClosed")
            await evaluate(
                "(()=>{globalThis.limited=new WebSocket("
                + json.dumps(f"ws://127.0.0.1:{port}/limit")
                + ");limited.onopen=()=>limited.send('x'.repeat(256*1024+1));limited.onclose=()=>globalThis.limitClosed=true;return true})()"
            )
            for _ in range(80):
                if await evaluate("!!globalThis.limitClosed"):
                    break
                await asyncio.sleep(0.05)
            assert await evaluate("!!globalThis.limitClosed")
            await evaluate(
                "(()=>{globalThis.pending=new WebSocket("
                + json.dumps(f"ws://127.0.0.1:{port}/navigation")
                + ");pending.onopen=()=>globalThis.opened=true;return true})()"
            )
            for _ in range(80):
                if await evaluate("!!globalThis.opened"):
                    break
                await asyncio.sleep(0.05)
            assert await evaluate("!!globalThis.opened")
            changed = (
                await client.call_tool(
                    "browser_navigate",
                    {
                        "session_id": sid,
                        "url": f"http://127.0.0.1:{port}/next",
                        "force_js": True,
                    },
                )
            ).structuredContent
            assert changed["success"], changed
            for _ in range(80):
                if "/navigation" in closed_connections:
                    break
                await asyncio.sleep(0.05)
                await evaluate("true")
            assert "/navigation" in closed_connections
            await client.call_tool("browser_close", {"session_id": sid})

    try:
        asyncio.run(run())
    finally:
        websocket.shutdown()
        websocket_thread.join(timeout=2)


@pytest.mark.browser
def test_foreign_frame_websocket_is_denied_before_broker_dial(site, monkeypatch):
    """A real child frame on another port cannot borrow the parent origin."""
    from unittest.mock import AsyncMock

    from aerobrowse import websocket_broker
    from aerobrowse.engine import AeroBrowser
    from aerobrowse.security import NetworkPolicy
    from benchmarks.compatibility.fixtures import fixture_servers

    dial = AsyncMock(side_effect=ConnectionRefusedError)
    monkeypatch.setattr(websocket_broker, "_dial", dial)
    with (
        fixture_servers({"/child": "<p>Child fixture</p>"}) as child,
        AeroBrowser(
            "fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
        ) as browser,
    ):
        assert browser.fetch(site + "/form")["success"]
        page = browser._fidelity.current_page
        page.evaluate(
            """url => new Promise(resolve => {
                const frame = document.createElement('iframe');
                frame.onload = () => resolve(true);
                frame.src = url;
                document.body.append(frame);
            })""",
            child + "/child",
        )
        frame = page.frame(url=child + "/child")
        assert frame is not None and frame.url != page.url
        target = site.replace("http:", "ws:") + "/socket"
        frame.evaluate(
            """url => {
            const ws = new WebSocket(url);
            ws.onclose = () => window.socketClosed = true;
        }""",
            target,
        )
        frame.wait_for_function("window.socketClosed === true", timeout=5000)
        dial.assert_not_awaited()
        # A top-level connection reaches the inert dialer once the frame is gone.
        page.locator("iframe").evaluate("frame => frame.remove()")
        page.evaluate(
            """url => {
            const ws = new WebSocket(url);
            ws.onclose = () => window.socketClosed = true;
        }""",
            target,
        )
        page.wait_for_function("window.socketClosed === true", timeout=5000)
        dial.assert_awaited_once()
