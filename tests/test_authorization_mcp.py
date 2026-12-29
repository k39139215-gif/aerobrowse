"""Exact-origin credentials through both real MCP servers and isolated browsers."""

import asyncio
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from playwright.sync_api import sync_playwright

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(
        sys.platform != "linux", reason="requires isolated Linux Chromium"
    ),
]


@pytest.mark.parametrize("backend", ["python", "native"])
def test_authorization_origin_redirect_isolation_clear_and_redaction(backend):
    if backend == "native" and not os.environ.get("AEROBROWSE_NATIVE_BINARY"):
        if os.environ.get("AEROBROWSE_NATIVE_REQUIRED") == "1":
            pytest.fail("required compiled native executable is missing")
        pytest.skip("native browser job supplies compiled executable")
    credential = "Bearer owned-authorization-fixture"
    received = []
    origins = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append(
                (self.server.server_port, self.path, self.headers.get("Authorization"))
            )
            if self.path in {"/same-redirect", "/cross-redirect", "/blocked-redirect"}:
                self.send_response(302)
                destination = {
                    "/same-redirect": "/account",
                    "/cross-redirect": origins[1] + "/account",
                    "/blocked-redirect": "http://169.254.169.254/latest/meta-data/",
                }[self.path]
                self.send_header("Location", destination)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if self.path == "/account":
                text = (
                    "Authorized account"
                    if self.headers.get("Authorization") == credential
                    else "Anonymous account"
                )
                self.wfile.write(f"<h1>{text}</h1>".encode())
            elif self.path == "/assets":
                self.wfile.write(
                    (
                        f'<h1>Assets</h1><img src="/asset"><img src="{origins[1]}/asset">'
                    ).encode()
                )
            else:
                self.wfile.write(b"<h1>Owned authorization fixture</h1>")

        def log_message(self, *args):
            pass

    servers = [ThreadingHTTPServer(("127.0.0.1", 0), Handler) for _ in range(2)]
    origins.extend(f"http://127.0.0.1:{server.server_port}" for server in servers)
    threads = [Thread(target=server.serve_forever, daemon=True) for server in servers]
    for thread in threads:
        thread.start()
    environment = {
        **os.environ,
        "AEROBROWSE_ENABLE_SENSITIVE_TOOLS": "1",
        "AEROBROWSE_ALLOW_NETWORKS": "127.0.0.1/32",
        "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
        "AEROBROWSE_SESSION_TASKS": "256",
    }
    if backend == "native":
        binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
        if not binary:
            pytest.fail("native executable is required for authorization integration")
        with sync_playwright() as playwright:
            environment["AEROBROWSE_CHROMIUM"] = os.environ.get(
                "AEROBROWSE_TEST_CHROMIUM", playwright.chromium.executable_path
            )
        command, arguments = binary, ["native-mcp"]
    else:
        command, arguments = sys.executable, ["-m", "aerobrowse.mcp_server"]
    parameters = StdioServerParameters(command=command, args=arguments, env=environment)

    async def run():
        async with (
            stdio_client(parameters) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()

            async def call(name, **arguments):
                response = await client.call_tool(name, arguments)
                result = response.structuredContent
                assert credential not in str(result)
                return result

            page = await call("browser_navigate", url=origins[0] + "/account")
            assert page["success"], page
            assert "Anonymous account" in page["markdown"]
            sid = page["session_id"]
            configured = await call(
                "browser_authorization",
                session_id=sid,
                origin=origins[0],
                value=credential,
            )
            assert configured["success"] and configured["configured"], configured
            for origin, value in [
                (origins[0] + "/path", credential),
                (origins[0], "Bearer bad\r\nX: injected"),
            ]:
                invalid = await call(
                    "browser_authorization", session_id=sid, origin=origin, value=value
                )
                assert not invalid["success"], invalid
            page = await call(
                "browser_navigate", session_id=sid, url=origins[0] + "/same-redirect"
            )
            assert page["success"] and "Authorized account" in page["markdown"], page
            assert any(
                port == servers[0].server_port
                and path == "/account"
                and value == credential
                for port, path, value in received
            )

            page = await call(
                "browser_navigate", session_id=sid, url=origins[0] + "/cross-redirect"
            )
            assert page["success"] and "Anonymous account" in page["markdown"], page
            assert all(
                value is None
                for port, _, value in received
                if port == servers[1].server_port
            )
            page = await call(
                "browser_navigate", session_id=sid, url=origins[0] + "/assets"
            )
            assert page["success"], page
            own_assets = [
                value
                for port, path, value in received
                if port == servers[0].server_port and path == "/asset"
            ]
            foreign_assets = [
                value
                for port, path, value in received
                if port == servers[1].server_port and path == "/asset"
            ]
            assert own_assets == [credential], own_assets
            assert foreign_assets == [None], foreign_assets
            diagnostics = await call("browser_network_requests", session_id=sid)
            assert diagnostics["success"], diagnostics

            async with (
                stdio_client(parameters) as (other_read, other_write),
                ClientSession(other_read, other_write) as other,
            ):
                await other.initialize()
                denied = (
                    await other.call_tool(
                        "browser_authorization",
                        {"session_id": sid, "origin": origins[0], "value": credential},
                    )
                ).structuredContent
                assert denied["error"]["code"] == "SESSION_NOT_FOUND", denied
                isolated = (
                    await other.call_tool(
                        "browser_navigate", {"url": origins[0] + "/account"}
                    )
                ).structuredContent
                assert (
                    isolated["success"] and "Anonymous account" in isolated["markdown"]
                ), isolated

            blocked = await call(
                "browser_navigate", session_id=sid, url=origins[0] + "/blocked-redirect"
            )
            assert not blocked["success"], blocked
            page = await call(
                "browser_navigate", session_id=sid, url=origins[0] + "/account"
            )
            assert page["success"] and "Authorized account" in page["markdown"], page
            cleared = await call(
                "browser_authorization", session_id=sid, origin=origins[0]
            )
            assert cleared["success"] and not cleared["configured"], cleared
            page = await call(
                "browser_navigate", session_id=sid, url=origins[0] + "/account"
            )
            assert page["success"] and "Anonymous account" in page["markdown"], page
            assert (
                await call(
                    "browser_authorization",
                    session_id=sid,
                    origin=origins[0],
                    value=credential,
                )
            )["success"]
            assert (
                await call(
                    "browser_authorization",
                    session_id=sid,
                    origin=origins[1],
                    value=credential,
                )
            )["success"]
            page = await call(
                "browser_navigate", session_id=sid, url=origins[0] + "/account"
            )
            assert page["success"] and "Anonymous account" in page["markdown"], page
            page = await call(
                "browser_navigate", session_id=sid, url=origins[1] + "/account"
            )
            assert page["success"] and "Authorized account" in page["markdown"], page
            assert (
                await call("browser_authorization", session_id=sid, origin=origins[1])
            )["success"]
            assert (await call("browser_close", session_id=sid))["success"]

    try:
        asyncio.run(run())
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join(timeout=3)
