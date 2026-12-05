"""Exercise the compiled native MCP server using the official client."""

import asyncio
import base64
import os
import sys

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from playwright.sync_api import sync_playwright

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(sys.platform != "linux", reason="native Linux namespace"),
]


def test_native_mcp_page_tools_owned_sessions_and_content(site):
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
        command=binary,
        args=["native-mcp"],
        env={
            **os.environ,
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
            tools = (await client.list_tools()).tools
            assert len(tools) == 24

            async def call(tool_name, **args):
                result = await client.call_tool(tool_name, args)
                return result.structuredContent

            page = await call("browser_navigate", url=site + "/form", compact=True)
            assert page["success"] and "Form fixture" in page["markdown"], page
            sid = page["session_id"]
            async with (
                stdio_client(params) as (other_read, other_write),
                ClientSession(other_read, other_write) as other,
            ):
                await other.initialize()
                denied = await other.call_tool("browser_snapshot", {"session_id": sid})
                assert denied.isError
                assert denied.structuredContent["error"]["code"] == "SESSION_NOT_FOUND"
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
