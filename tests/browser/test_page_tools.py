import base64

import pytest
from fastmcp import Client

from aerobrowse import AeroBrowser
from aerobrowse.runtime import ResourceLimits
from aerobrowse.security import NetworkPolicy

pytestmark = pytest.mark.browser


def test_sdk_page_tools_compact_output_and_session_isolation(site):
    options = {
        "default_mode": "fidelity",
        "policy": NetworkPolicy(allow_networks=("127.0.0.1/32",)),
        "resource_limits": ResourceLimits(processes=256),
    }
    with AeroBrowser(**options) as browser:
        page = browser.fetch(site + "/form", compact=True)
        assert page["success"], page
        assert page["output_format"] == "compact"
        field = next(
            action for action in page["actions"] if action["role"] == "textbox"
        )
        assert browser.fill(field["id"], "Ada", page["generation"])["success"]
        full = browser.snapshot()
        compact = browser.snapshot(compact=True)
        assert compact["markdown"] == full["markdown"]
        assert "tables" not in compact and "tables" in full
        assert (
            compact["serialized_output"]["tokens"] < full["serialized_output"]["tokens"]
        )
        old = compact["actions"][0]
        result = browser.evaluate(
            "({title:document.title, text:document.querySelector('p').textContent})"
        )
        assert result["success"] and result["value"]["title"] == "Form fixture", result
        assert (
            browser.click(old["id"], compact["generation"])["error"]["code"]
            == "STALE_ACTION_ID"
        )
        assert (
            browser.evaluate("(()=>{throw new Error('PRIVATE')})()")["error"]["code"]
            == "EVALUATION_FAILED"
        )
        assert (
            browser.evaluate("'x'.repeat(1100000)")["error"]["code"]
            == "RESPONSE_TOO_LARGE"
        )
        assert (
            browser.evaluate("(()=>{while(true){}})()", timeout_ms=50)["error"]["code"]
            == "EVALUATION_TIMEOUT"
        )
        assert browser.evaluate("2+2")["value"] == 4
        for area in ("local", "session"):
            assert browser.storage(area, "set", "a", "secret-世界")["success"]
            assert browser.storage(area, "get", "a")["value"] == "secret-世界"
            assert browser.storage(area)["value"] == {"a": "secret-世界"}
            assert browser.storage(area, "remove", "a")["success"]
            assert browser.storage(area, "get", "a")["value"] is None
            assert browser.storage(area, "set", "b", "value")["success"]
            assert browser.storage(area, "clear")["success"]
            assert browser.storage(area)["value"] == {}
        assert browser.cookies("set", "test", "cookie-value")["success"]
        assert browser.cookies(name="test")["cookies"][0]["value"] == "cookie-value"
        assert browser.cookies("clear", "test")["success"]
        assert browser.cookies(name="test")["cookies"] == []
        pdf = browser.pdf()
        assert pdf.startswith(b"%PDF-") and len(pdf) > 1000
        import os
        from pathlib import Path

        if destination := os.environ.get("AERO_TEST_PDF"):
            Path(destination).write_bytes(pdf)
        assert browser.storage("local", "set", "private", "owned")["success"]
        assert browser.cookies("set", "private", "owned")["success"]
    with AeroBrowser(**options) as other:
        assert other.fetch(site + "/form")["success"]
        assert other.storage()["value"] == {}
        assert other.cookies()["cookies"] == []


def test_evaluation_network_policy_and_storage_origin_boundary(site):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    hits = []

    class Canary(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    canary = ThreadingHTTPServer(("127.0.0.2", 0), Canary)
    thread = Thread(target=canary.serve_forever, daemon=True)
    thread.start()
    alternate = ThreadingHTTPServer(("127.0.0.1", 0), Canary)
    alternate_thread = Thread(target=alternate.serve_forever, daemon=True)
    alternate_thread.start()
    try:
        with AeroBrowser(
            default_mode="fidelity",
            policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
            resource_limits=ResourceLimits(processes=256),
        ) as browser:
            assert browser.fetch(site + "/form")["success"]
            result = browser.evaluate(
                "(()=>{const img=new Image();img.src='http://127.0.0.2:"
                + str(canary.server_port)
                + "/canary';document.body.append(img);return true})()"
            )
            assert result["success"], result
            assert browser.evaluate("(()=>{return true})()")["success"]
            assert hits == []
            assert browser.storage("local", "set", "same-origin", "private")["success"]
            other_origin = browser.new_tab(f"http://127.0.0.1:{alternate.server_port}/")
            assert other_origin["success"], other_origin
            assert browser.storage()["value"] == {}
            assert browser.storage("invalid")["error"]["code"] == "INVALID_ARGUMENT"
            assert (
                browser.evaluate("Promise.resolve(1)")["error"]["code"]
                == "UNSUPPORTED_RESULT"
            )
            assert (
                browser.evaluate("Symbol('x')")["error"]["code"] == "UNSUPPORTED_RESULT"
            )
    finally:
        canary.shutdown()
        canary.server_close()
        thread.join(timeout=5)
        alternate.shutdown()
        alternate.server_close()
        alternate_thread.join(timeout=5)


@pytest.mark.asyncio
async def test_mcp_page_tools_and_ownership(site, monkeypatch):
    import runpy
    from pathlib import Path

    monkeypatch.setenv("AEROBROWSE_ENABLE_SENSITIVE_TOOLS", "1")
    monkeypatch.setenv("AEROBROWSE_ALLOW_NETWORKS", "127.0.0.1/32")
    monkeypatch.setenv("AEROBROWSE_SESSION_TASKS", "256")
    # Construct an isolated registry without changing the default server used by other tests.
    server = runpy.run_path(str(Path(__file__).parents[2] / "aerobrowse/mcp_server.py"))
    manager = server["sessions"]
    try:
        async with Client(server["mcp"]) as client, Client(server["mcp"]) as other:
            nav = await client.call_tool(
                "browser_navigate",
                {"url": site + "/form", "force_js": True, "compact": True},
            )
            assert nav.data["success"], nav.data
            sid = nav.data["session_id"]
            for tool, arguments in (
                ("browser_evaluate", {"expression": "document.title"}),
                (
                    "browser_storage",
                    {"action": "set", "key": "mcp", "value": "roundtrip"},
                ),
                (
                    "browser_cookies",
                    {"action": "set", "name": "mcp", "value": "roundtrip"},
                ),
                ("browser_pdf", {}),
            ):
                result = await client.call_tool(tool, {"session_id": sid, **arguments})
                assert result.data["success"], result.data
                if tool == "browser_pdf":
                    assert base64.b64decode(result.data["data"]).startswith(b"%PDF-")
                denied = await other.call_tool(tool, {"session_id": sid, **arguments})
                assert denied.data["error"]["code"] == "SESSION_NOT_FOUND"
            storage = await client.call_tool("browser_storage", {"session_id": sid})
            assert storage.data["value"] == {"mcp": "roundtrip"}
            cookies = await client.call_tool("browser_cookies", {"session_id": sid})
            assert cookies.data["cookies"][0]["value"] == "roundtrip"
    finally:
        await manager.close_all()


def test_stdio_mcp_page_tools(site, monkeypatch):
    from benchmarks.agent.workflows import MCPBrowser

    monkeypatch.setenv("AEROBROWSE_ENABLE_SENSITIVE_TOOLS", "1")
    browser = MCPBrowser()
    try:
        page = browser.fetch(site + "/form")
        assert page["success"], page
        assert browser.call("browser_evaluate", expression="6*7")["value"] == 42
        assert browser.call("browser_storage", action="set", key="stdio", value="data")[
            "success"
        ]
        assert browser.call("browser_storage")["value"] == {"stdio": "data"}
        assert browser.call(
            "browser_cookies", action="set", name="stdio", value="cookie"
        )["success"]
        assert browser.call("browser_cookies")["cookies"][0]["value"] == "cookie"
        assert base64.b64decode(browser.call("browser_pdf")["data"]).startswith(
            b"%PDF-"
        )
        assert (
            browser.call("browser_snapshot", compact=True)["output_format"] == "compact"
        )
    finally:
        browser.close()
