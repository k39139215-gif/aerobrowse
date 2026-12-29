"""Exercise the compiled native MCP server using the official client."""

import asyncio
import base64
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from playwright.sync_api import sync_playwright

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(sys.platform != "linux", reason="native Linux namespace"),
]


@pytest.mark.parametrize("entrypoint", ["native", "cli"])
def test_native_mcp_page_tools_owned_sessions_and_content(site, entrypoint):
    binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
    if not binary and os.environ.get("AEROBROWSE_NATIVE_REQUIRED") == "1":
        pytest.fail("required compiled native executable is missing")
    if not binary:
        pytest.skip("native browser job supplies compiled executable")
    with sync_playwright() as playwright:
        executable = os.environ.get(
            "AEROBROWSE_TEST_CHROMIUM", playwright.chromium.executable_path
        )
    params = StdioServerParameters(
        command=binary if entrypoint == "native" else sys.executable,
        args=["native-mcp"]
        if entrypoint == "native"
        else [
            "-m",
            "aerobrowse.cli",
            "mcp",
            "--engine",
            "native",
            "--native-binary",
            binary,
        ],
        cwd=str(Path(__file__).resolve().parents[1]),
        env={
            **os.environ,
            "AEROBROWSE_ENABLE_SENSITIVE_TOOLS": "1",
            "AEROBROWSE_CHROMIUM": executable,
            "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
        },
    )

    async def run():
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            for name in ("browser_network_requests", "browser_console_messages"):
                limit = tools[name].inputSchema["properties"]["limit"]
                assert (limit["minimum"], limit["maximum"]) == (1, 100)

            async def call(tool_name, **args):
                result = await client.call_tool(tool_name, args)
                return result.structuredContent

            page = await call("browser_navigate", url=site + "/form", compact=True)
            assert page["success"] and "Form fixture" in page["markdown"], page
            sid = page["session_id"]
            assert (
                await call(
                    "browser_evaluate",
                    session_id=sid,
                    expression="(()=>{console.info('native diagnostic fixture');return true})()",
                )
            )["success"]
            network = await call("browser_network_requests", session_id=sid)
            assert any(
                row["url"] == site + "/form"
                and row["status"] == 200
                and row["outcome"] == "complete"
                for row in network["requests"]
            ), network
            console = await call("browser_console_messages", session_id=sid)
            assert {"type": "info", "message": "native diagnostic fixture"} in console[
                "messages"
            ], console
            async with (
                stdio_client(params) as (other_read, other_write),
                ClientSession(other_read, other_write) as other,
            ):
                await other.initialize()
                denied = await other.call_tool("browser_snapshot", {"session_id": sid})
                assert denied.isError
                assert denied.structuredContent["error"]["code"] == "SESSION_NOT_FOUND"
                for name in ("browser_network_requests", "browser_console_messages"):
                    denied = await other.call_tool(name, {"session_id": sid})
                    assert denied.isError
                    assert (
                        denied.structuredContent["error"]["code"] == "SESSION_NOT_FOUND"
                    )
            for name in ("browser_network_requests", "browser_console_messages"):
                invalid = await call(name, session_id=sid, limit=0)
                assert invalid["error"]["code"] == "INVALID_ARGUMENT", invalid
            waited = await call(
                "browser_wait",
                session_id=sid,
                name="Update",
                role="button",
                action_id=None,
                generation=None,
                timeout_ms=30000,
            )
            assert waited["success"] and waited["wait"]["matched_action_ids"], waited
            page = waited
            found = await call(
                "browser_find_text", session_id=sid, query="Form fixture"
            )
            assert found["matches"] and found["request_id"]
            field = next(a for a in page["actions"] if a["label"] == "Name")
            page = await call(
                "browser_fill",
                session_id=sid,
                action_id=field["id"],
                generation=page["generation"],
                value="Ada",
            )
            assert page["success"], page
            assert (
                await call(
                    "browser_evaluate",
                    session_id=sid,
                    expression="document.querySelector('input').value",
                )
            )["value"] == "Ada"
            for name, args in (
                ("browser_storage", {"action": "set", "key": "native", "value": "mcp"}),
                (
                    "browser_cookies",
                    {"action": "set", "name": "native", "value": "mcp"},
                ),
            ):
                assert (await call(name, session_id=sid, **args))["success"]
                denied = await call(name, session_id="f" * 32, **args)
                assert denied["error"]["code"] == "SESSION_NOT_FOUND"
            assert (await call("browser_storage", session_id=sid))["value"] == {
                "native": "mcp"
            }
            assert (await call("browser_cookies", session_id=sid))["cookies"][0][
                "value"
            ] == "mcp"
            pdf = await call("browser_pdf", session_id=sid)
            assert base64.b64decode(pdf["data"]).startswith(b"%PDF-")
            if path := os.environ.get("AERO_TEST_NATIVE_PDF"):
                from pathlib import Path

                Path(path).write_bytes(base64.b64decode(pdf["data"]))
            found = await call(
                "browser_find_text", session_id=sid, query="Form fixture"
            )
            assert found["matches"], found
            snapshot = await call("browser_snapshot", session_id=sid, compact=True)
            choice = next(a for a in snapshot["actions"] if a["label"] == "Choice")
            snapshot = await call(
                "browser_select",
                session_id=sid,
                action_id=choice["id"],
                generation=snapshot["generation"],
                value="b",
            )
            assert snapshot["success"], snapshot
            agree = next(a for a in snapshot["actions"] if a["label"] == "Agree")
            snapshot = await call(
                "browser_check",
                session_id=sid,
                action_id=agree["id"],
                generation=snapshot["generation"],
                checked=True,
            )
            assert snapshot["success"], snapshot
            update = next(a for a in snapshot["actions"] if a["label"] == "Update")
            snapshot = await call(
                "browser_click",
                session_id=sid,
                action_id=update["id"],
                generation=snapshot["generation"],
            )
            assert "Changed by JavaScript" in snapshot["markdown"], snapshot
            screenshot = await call("browser_screenshot", session_id=sid)
            assert base64.b64decode(screenshot["data"]).startswith(b"\x89PNG\r\n\x1a\n")
            assert (await call("browser_scroll", session_id=sid, y=200))["success"]
            tab = await call("browser_new_tab", session_id=sid, url=site + "/form")
            assert tab["success"], tab
            assert len((await call("browser_tabs", session_id=sid))["tabs"]) == 2
            assert (
                await call(
                    "browser_switch_tab", session_id=sid, tab_id=snapshot["tab_id"]
                )
            )["success"]
            assert (
                await call("browser_close_tab", session_id=sid, tab_id=tab["tab_id"])
            )["success"]
            assert (await call("browser_reload", session_id=sid))["success"]
            malformed = await client.call_tool(
                "browser_snapshot", {"session_id": sid, "compact": "yes"}
            )
            assert malformed.isError
            assert (await call("browser_close", session_id=sid))["success"]
            assert (await call("browser_snapshot", session_id=sid))["error"][
                "code"
            ] == "SESSION_NOT_FOUND"

    asyncio.run(run())


def test_native_mcp_authenticated_form_session_cookie_scope_and_redaction():
    binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
    if not binary and os.environ.get("AEROBROWSE_NATIVE_REQUIRED") == "1":
        pytest.fail("required compiled native executable is missing")
    if not binary:
        pytest.skip("native browser job supplies compiled executable")

    with sync_playwright() as playwright:
        executable = os.environ.get(
            "AEROBROWSE_TEST_CHROMIUM", playwright.chromium.executable_path
        )
    credential = "native-mcp-fixture-password"
    session_secret = "native-mcp-fixture-session-secret"
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            cookies = self.headers.get("Cookie", "")
            received.append((self.server.server_address[0], self.path, cookies))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            if self.path == "/logout":
                self.send_header("Set-Cookie", "session=; Max-Age=0; HttpOnly; Path=/")
            self.end_headers()
            if self.path == "/login":
                self.wfile.write(
                    b'<h1>Sign in</h1><form method="post" action="/login">'
                    b'<label>Password<input type="password" name="password"></label>'
                    b'<button type="submit">Sign in</button></form>'
                )
            elif self.path == "/account" and f"session={session_secret}" in cookies:
                self.wfile.write(b"<h1>Authenticated account</h1>")
            else:
                self.wfile.write(b"<h1>Public page</h1>")

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if body != f"password={credential}".encode():
                self.send_error(403)
                return
            self.send_response(303)
            self.send_header("Location", "/account")
            self.send_header(
                "Set-Cookie",
                f"session={session_secret}; HttpOnly; SameSite=Strict; Path=/",
            )
            self.send_header("Set-Cookie", "private=path-scoped; Path=/private")
            self.send_header(
                "Set-Cookie", "foreign=must-not-exist; Domain=127.0.0.2; Path=/"
            )
            self.end_headers()

        def log_message(self, *args):
            pass

    servers = [
        ThreadingHTTPServer((host, 0), Handler) for host in ("127.0.0.1", "127.0.0.2")
    ]
    threads = [Thread(target=server.serve_forever, daemon=True) for server in servers]
    for thread in threads:
        thread.start()
    primary, foreign = [
        f"http://{server.server_address[0]}:{server.server_port}" for server in servers
    ]

    params = StdioServerParameters(
        command=binary,
        args=["native-mcp"],
        env={
            **os.environ,
            "AEROBROWSE_CHROMIUM": executable,
            "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.0/8",
        },
    )

    async def run():
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()

            async def call(tool_name, **args):
                result = await client.call_tool(tool_name, args)
                return result.structuredContent

            page = await call("browser_navigate", url=primary + "/login")
            assert page["success"], page
            sid = page["session_id"]
            secret_field = next(
                action
                for action in page["actions"]
                if action["input_type"] == "password"
            )
            page = await call(
                "browser_fill",
                session_id=sid,
                action_id=secret_field["id"],
                generation=page["generation"],
                value=credential,
            )
            assert page["success"], page
            assert credential not in str(page)
            submit = next(
                action for action in page["actions"] if action["label"] == "Sign in"
            )
            page = await call(
                "browser_click",
                session_id=sid,
                action_id=submit["id"],
                generation=page["generation"],
            )
            assert page["success"] and "Authenticated account" in page["markdown"], page
            assert session_secret not in str(page)

            async with (
                stdio_client(params) as (other_read, other_write),
                ClientSession(other_read, other_write) as other,
            ):
                await other.initialize()
                isolated = await other.call_tool(
                    "browser_navigate", {"url": primary + "/account"}
                )
                isolated_page = isolated.structuredContent
                assert isolated_page["success"], isolated_page
                assert "Authenticated account" not in isolated_page["markdown"]

            private = await call(
                "browser_navigate", session_id=sid, url=primary + "/private/details"
            )
            assert private["success"], private
            private_cookie = next(
                cookies
                for host, path, cookies in reversed(received)
                if host == "127.0.0.1" and path == "/private/details"
            )
            assert "private=path-scoped" in private_cookie
            assert f"session={session_secret}" in private_cookie

            public = await call(
                "browser_navigate", session_id=sid, url=primary + "/public"
            )
            assert public["success"], public
            public_cookie = next(
                cookies
                for host, path, cookies in reversed(received)
                if host == "127.0.0.1" and path == "/public"
            )
            assert "private=" not in public_cookie

            foreign_page = await call(
                "browser_navigate", session_id=sid, url=foreign + "/account"
            )
            assert foreign_page["success"]
            assert "Authenticated account" not in foreign_page["markdown"]
            foreign_cookies = [
                cookies for host, _, cookies in received if host == "127.0.0.2"
            ]
            assert foreign_cookies and all(not cookies for cookies in foreign_cookies)

            await call("browser_navigate", session_id=sid, url=primary + "/logout")
            after_logout = await call(
                "browser_navigate", session_id=sid, url=primary + "/account"
            )
            assert after_logout["success"]
            assert "Authenticated account" not in after_logout["markdown"]
            assert credential not in str(after_logout)
            assert session_secret not in str(after_logout)
            assert (await call("browser_close", session_id=sid))["success"]

    try:
        asyncio.run(run())
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join(timeout=3)
