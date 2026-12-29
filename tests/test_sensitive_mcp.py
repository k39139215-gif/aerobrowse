"""Test both startup policies through MCP discovery and invocation."""

import os
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

TOOLS = {
    "browser_evaluate": {"expression": "1"},
    "browser_session_state": {},
    "browser_cookies": {},
    "browser_authorization": {"origin": "https://example.org"},
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "backend", ["python", pytest.param("native", marks=pytest.mark.browser)]
)
@pytest.mark.parametrize("flag", [None, "0", "true", "1"])
async def test_sensitive_tools_require_explicit_server_opt_in(backend, flag):
    env = dict(os.environ)
    env.pop("AEROBROWSE_ENABLE_SENSITIVE_TOOLS", None)
    # An earlier experimental flag must never silently grant access.
    env["AEROBROWSE_MCP_SENSITIVE_TOOLS"] = "1"
    if flag is not None:
        env["AEROBROWSE_ENABLE_SENSITIVE_TOOLS"] = flag
    command, args = sys.executable, ["-m", "aerobrowse.mcp_server"]
    if backend == "native":
        command, args = env["AEROBROWSE_NATIVE_BINARY"], ["native-mcp"]
    params = StdioServerParameters(command=command, args=args, env=env)
    async with (
        stdio_client(params) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert {"browser_navigate", "browser_snapshot", "browser_capabilities"} <= names
        caps = (await client.call_tool("browser_capabilities", {})).structuredContent
        ops = {op.removeprefix("browser_") for op in caps["operations"]}
        for name, arguments in TOOLS.items():
            op = name.removeprefix("browser_")
            assert (name in names) == (flag == "1")
            assert (op in ops) == (flag == "1")
            reply = await client.call_tool(name, {"session_id": "a" * 32, **arguments})
            if flag == "1":
                assert reply.structuredContent["error"]["code"] == "SESSION_NOT_FOUND"
            else:
                assert op not in caps
                assert reply.isError
                if backend == "native":
                    assert reply.structuredContent["error"]["code"] == "UNKNOWN_TOOL"
                else:
                    assert not reply.structuredContent
