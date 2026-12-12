"""Explicit read-only public-site smoke check, outside the default test suite."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.async_api import async_playwright

SITES = [
    ("https://example.com", "Example Domain"),
    ("https://docs.python.org/3/", "Python"),
    ("https://developer.mozilla.org/en-US/docs/Web/API/WebSocket", "WebSocket"),
]


async def run():
    results = []
    async with async_playwright() as playwright:
        chromium = playwright.chromium.executable_path
    for backend in ("python", "native"):
        environment = {**os.environ, "AEROBROWSE_CHROMIUM": chromium}
        command = (
            sys.executable
            if backend == "python"
            else os.environ["AEROBROWSE_NATIVE_BINARY"]
        )
        arguments = (
            ["-m", "aerobrowse.mcp_server"] if backend == "python" else ["native-mcp"]
        )
        async with (
            stdio_client(
                StdioServerParameters(command=command, args=arguments, env=environment)
            ) as (reader, writer),
            ClientSession(reader, writer) as client,
        ):
            await client.initialize()
            for url, expected in SITES:
                started = time.monotonic()
                result = (
                    await client.call_tool(
                        "browser_navigate", {"url": url, "force_js": True}
                    )
                ).structuredContent
                sid = result.get("session_id")
                success = bool(
                    result.get("success") and expected in result.get("markdown", "")
                )
                record = {
                    "backend": backend,
                    "url": url,
                    "passed": success,
                    "seconds": round(time.monotonic() - started, 3),
                    "error": result.get("error"),
                    "markdown_characters": len(result.get("markdown", "")),
                }
                if success:
                    diagnostics = (
                        await client.call_tool(
                            "browser_network_requests", {"session_id": sid, "limit": 10}
                        )
                    ).structuredContent
                    record["diagnostics_success"] = bool(diagnostics.get("success"))
                    record["passed"] = bool(
                        record["passed"] and record["diagnostics_success"]
                    )
                results.append(record)
                print(json.dumps(record), flush=True)
                if sid:
                    await client.call_tool("browser_close", {"session_id": sid})
    output = Path(
        os.environ.get(
            "AERO_ACCEPTANCE_OUTPUT", "/home/kartik/aerobrowse-linux/public-sites.json"
        )
    )
    output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return all(result["passed"] for result in results)


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(run()) else 1)
