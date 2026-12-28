import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from fastmcp import Client

from aerobrowse.mcp_server import browser_find_text, mcp, sessions
from aerobrowse.views import find_text


def test_protocol_tools_and_cross_client_isolation():
    async def run():
        async with Client(mcp) as a, Client(mcp) as b:
            tools = {t.name: t for t in await a.list_tools()}
            capabilities = (await a.call_tool("browser_capabilities", {})).data
            assert {"capabilities", "find_text"} <= set(capabilities["operations"])
            assert "zero or one" in capabilities["websockets"]["python"]
            assert "16 offered" in capabilities["websockets"]["native"]
            assert sessions._prepared_worker is None
            assert sessions.active_sessions == 0
            for name in ("browser_navigate", "browser_snapshot"):
                budgets = tools[name].inputSchema["properties"]["max_tokens"]["anyOf"]
                assert {"type": "integer", "minimum": 512, "maximum": 32768} in budgets
                invalid = await a.call_tool(
                    name,
                    {
                        "max_tokens": True,
                        **(
                            {"url": "http://127.0.0.1/"}
                            if name == "browser_navigate"
                            else {"session_id": "a" * 32}
                        ),
                    },
                    raise_on_error=False,
                )
                assert invalid.is_error and not sessions.active_sessions
            assert {
                "browser_select",
                "browser_scroll",
                "browser_wait",
                "browser_close",
                "browser_tabs",
                "browser_new_tab",
                "browser_switch_tab",
                "browser_close_tab",
                "browser_back",
                "browser_forward",
                "browser_find_text",
                "browser_network_requests",
                "browser_console_messages",
            } <= tools.keys()
            assert "generation" in tools["browser_click"].inputSchema["required"]
            assert tools["browser_wait"].inputSchema["required"] == ["session_id"]
            assert "name" in tools["browser_wait"].inputSchema["properties"]
            assert "tab_id" in tools["browser_switch_tab"].inputSchema["required"]
            assert (
                tools["browser_new_tab"].inputSchema["properties"]["url"]["maxLength"]
                == 8192
            )
            response = await a.call_tool(
                "browser_navigate", {"url": "http://127.0.0.1"}
            )
            assert response.data["error"]["code"] == "BLOCKED_DESTINATION"
            sid = response.data["session_id"]
            for operation in ("browser_network_requests", "browser_console_messages"):
                limit = tools[operation].inputSchema["properties"]["limit"]
                assert (limit["minimum"], limit["maximum"]) == (1, 100)
                denied = await b.call_tool(operation, {"session_id": sid})
                assert denied.data["error"]["code"] == "SESSION_NOT_FOUND"
                empty = await a.call_tool(operation, {"session_id": sid})
                assert empty.data["error"]["code"] == "NO_ACTIVE_PAGE"
                invalid = await a.call_tool(
                    operation,
                    {"session_id": sid, "limit": 0},
                    raise_on_error=False,
                )
                assert invalid.is_error
            denied = await b.call_tool("browser_snapshot", {"session_id": sid})
            assert denied.data["error"]["code"] == "SESSION_NOT_FOUND"
            for operation in ("browser_tabs", "browser_back", "browser_forward"):
                denied = await b.call_tool(operation, {"session_id": sid})
                assert denied.data["error"]["code"] == "SESSION_NOT_FOUND"
            for operation in ("browser_switch_tab", "browser_close_tab"):
                denied = await b.call_tool(
                    operation, {"session_id": sid, "tab_id": "f" * 32}
                )
                assert denied.data["error"]["code"] == "SESSION_NOT_FOUND"
            own = await a.call_tool("browser_snapshot", {"session_id": sid})
            assert own.data["error"]["code"] == "NO_ACTIVE_PAGE"
            closed = await a.call_tool("browser_close", {"session_id": sid})
            assert closed.data["success"]
            assert sessions._prepared_worker is None
        await sessions.close_all()

    asyncio.run(run())


def test_find_text_search_is_bounded_and_unicode_safe(monkeypatch):
    async def fake_call(owner, session_id, operation, *args, **kwargs):
        assert owner == "owner"
        assert session_id == "s" * 32
        assert operation == "find_text"
        return {
            **find_text("Start Straße; finish Straße.", **kwargs),
            "request_id": "correlation",
        }

    monkeypatch.setattr(sessions, "call", fake_call)

    async def run():
        result = await browser_find_text(
            session_id="s" * 32,
            query="STRASSE",
            ctx=SimpleNamespace(session_id="owner"),
            max_results=1,
        )
        assert result["success"]
        assert result["request_id"] == "correlation"
        assert len(result["matches"]) == 1
        assert result["matches"][0]["position"] == 6
        assert "Straße" in result["matches"][0]["snippet"]
        assert result["truncated"] is True

    asyncio.run(run())


def test_find_text_does_not_match_partial_casefold_expansions():
    vectors = Path(__file__).parent / "vectors/find_text.json"
    for case in json.loads(vectors.read_text(encoding="utf-8")):
        result = find_text(
            case["text"],
            case["query"],
            case.get("case_sensitive", False),
            case.get("max_results", 5),
        )
        assert [m["position"] for m in result["matches"]] == case["positions"], case
        assert result["truncated"] is case["truncated"], case
