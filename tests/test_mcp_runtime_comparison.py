"""Opt-in, alternating end-to-end comparison; never a CI latency threshold."""

import asyncio
import hashlib
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.sync_api import sync_playwright


@pytest.mark.browser
def test_mcp_runtime_comparison(site):
    destination = os.environ.get("AEROBROWSE_COMPARISON_OUTPUT")
    if not destination:
        pytest.skip("set AEROBROWSE_COMPARISON_OUTPUT for the opt-in comparison")
    repo = Path(__file__).resolve().parents[1]
    receipt = Path(destination).resolve()
    receipt.parent.mkdir(parents=True, exist_ok=True)
    binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
    assert binary, "a current release native binary is required"
    with sync_playwright() as playwright:
        chromium = playwright.chromium.executable_path
    environment = {
        **os.environ,
        "AEROBROWSE_ENABLE_SENSITIVE_TOOLS": "1",
        "AEROBROWSE_CHROMIUM": chromium,
        "AEROBROWSE_ALLOW_NETWORKS": "127.0.0.1/32",
        "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
    }
    report = {
        "claim": "Compare existing Python and release Rust MCP paths on one owned form workflow.",
        "scope": "Concurrency 1; forced Chromium; fresh server/session each run; full snapshots.",
        "limitations": [
            "Different implementations and response metadata; not a language-only comparison.",
            "One tiny fixture is not representative of general websites.",
            "No runtime profiler: any performance attribution remains inconclusive.",
            "Warm OS/browser caches; first round is recorded but excluded from summaries.",
        ],
        "platform": platform.platform(),
        "python": sys.version,
        "cpu_count": os.cpu_count(),
        "load_start": os.getloadavg(),
        "native_sha256": hashlib.sha256(Path(binary).read_bytes()).hexdigest(),
        "runs": [],
        "errors": [],
    }

    async def run(backend, round_number):
        params = StdioServerParameters(
            command=binary if backend == "native" else sys.executable,
            args=["native-mcp"]
            if backend == "native"
            else ["-m", "aerobrowse.mcp_server"],
            env=environment,
            cwd=str(repo),
        )
        row = {"backend": backend, "round": round_number, "warmup": round_number == 0}
        report["runs"].append(row)
        start = time.perf_counter()
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            row["startup_ms"] = (time.perf_counter() - start) * 1000

            async def call(label, tool, **args):
                before = time.perf_counter()
                reply = await client.call_tool("browser_" + tool, args)
                row[label + "_ms"] = (time.perf_counter() - before) * 1000
                value = reply.structuredContent
                assert not reply.isError and value and value.get("success"), value
                return value

            workflow_start = time.perf_counter()
            page = await call("navigate", "navigate", url=site + "/form", force_js=True)
            assert "Form fixture" in page["markdown"]
            sid = page["session_id"]
            page = await call("snapshot", "snapshot", session_id=sid)
            field = next(a for a in page["actions"] if a["label"] == "Name")
            page = await call(
                "fill",
                "fill",
                session_id=sid,
                action_id=field["id"],
                generation=page["generation"],
                value="runtime comparison",
            )
            button = next(a for a in page["actions"] if a["label"] == "Update")
            page = await call(
                "click",
                "click",
                session_id=sid,
                action_id=button["id"],
                generation=page["generation"],
            )
            assert "Changed by JavaScript" in page["markdown"]
            actual = await call(
                "verify",
                "evaluate",
                session_id=sid,
                expression="({name:document.querySelector('input').value,text:document.querySelector('p').textContent})",
            )
            assert actual["value"] == {
                "name": "runtime comparison",
                "text": "Changed by JavaScript",
            }
            row["workflow_ms"] = (time.perf_counter() - workflow_start) * 1000
            await call("close", "close", session_id=sid)
            row["verified"] = True
        row["total_ms"] = (time.perf_counter() - start) * 1000

    async def compare():
        for round_number in range(6):
            order = (
                ("python", "native") if round_number % 2 == 0 else ("native", "python")
            )
            for backend in order:
                await run(backend, round_number)

    try:
        asyncio.run(compare())
    except BaseException as exc:
        report["errors"].append({"type": type(exc).__name__, "detail": str(exc)})
        raise
    finally:
        report["load_end"] = os.getloadavg()
        report["summary"] = {}
        for backend in ("python", "native"):
            rows = [
                r
                for r in report["runs"]
                if r["backend"] == backend and not r["warmup"] and r.get("verified")
            ]
            report["summary"][backend] = {"verified_runs": len(rows)}
            for metric in (
                "startup_ms",
                "navigate_ms",
                "snapshot_ms",
                "fill_ms",
                "click_ms",
                "verify_ms",
                "workflow_ms",
                "total_ms",
            ):
                values = [r[metric] for r in rows if metric in r]
                if values:
                    report["summary"][backend][metric] = {
                        "median": statistics.median(values),
                        "min": min(values),
                        "max": max(values),
                    }
        receipt.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
