"""CLI runtime selection must preserve stdio and never fall back silently."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


def invoke(*arguments, env=None):
    return subprocess.run(
        [sys.executable, "-m", "aerobrowse.cli", *arguments],
        check=False,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_cli_import_does_not_initialize_python_browser_stack():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import aerobrowse.cli; print('aerobrowse.sdk' in sys.modules, 'aerobrowse.mcp_server' in sys.modules)",
        ],
        check=False,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False False"


def test_native_binary_is_not_silently_ignored_by_python_engine():
    result = invoke("mcp", "--native-binary", "unused")
    assert result.returncode == 2
    assert not result.stdout
    assert "--native-binary requires --engine native" in result.stderr


@pytest.mark.parametrize("selection", [[], ["--engine", "python"]])
def test_python_cli_still_serves_mcp(selection):
    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "aerobrowse.cli", "mcp", *selection],
            cwd=str(ROOT),
        )
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert {"browser_navigate", "browser_snapshot", "browser_close"} <= tools
            reply = await client.call_tool("browser_capabilities", {})
            assert not reply.isError and reply.structuredContent["success"]

    asyncio.run(run())


@pytest.mark.skipif(sys.platform != "linux", reason="native Linux launcher")
@pytest.mark.parametrize(
    "configuration", ["missing", "absent", "directory", "not_executable"]
)
def test_native_launch_failure_is_stderr_only_without_python_fallback(
    tmp_path, configuration
):
    env = dict(os.environ)
    env.pop("AEROBROWSE_NATIVE_BINARY", None)
    arguments = ["mcp", "--engine", "native"]
    if configuration != "missing":
        target = tmp_path / "binary"
        if configuration == "directory":
            target.mkdir()
        elif configuration == "not_executable":
            target.write_text("not executable", encoding="utf-8")
            target.chmod(0o600)
        arguments += ["--native-binary", str(target)]
    result = invoke(*arguments, env=env)
    assert result.returncode != 0
    assert not result.stdout
    code = (
        "NATIVE_BINARY_REQUIRED"
        if configuration == "missing"
        else "NATIVE_RUNTIME_UNAVAILABLE"
    )
    assert result.stderr.startswith(code)


@pytest.mark.skipif(sys.platform != "linux", reason="exec process replacement")
@pytest.mark.parametrize("source", ["flag", "environment"])
def test_native_launcher_preserves_pid_stdio_environment_and_exit_status(
    tmp_path, source
):
    target = tmp_path / "owned-runtime"
    target.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "print(json.dumps({'pid':os.getpid(),'args':sys.argv[1:],'input':sys.stdin.readline().strip(),'marker':os.environ['AERO_LAUNCH_TEST']}),flush=True)\n"
        "print('runtime stderr',file=sys.stderr)\n"
        "raise SystemExit(7)\n",
        encoding="utf-8",
    )
    target.chmod(0o700)
    env = {**os.environ, "AERO_LAUNCH_TEST": "preserved"}
    env.pop("AEROBROWSE_NATIVE_BINARY", None)
    args = [sys.executable, "-m", "aerobrowse.cli", "mcp", "--engine", "native"]
    if source == "flag":
        # Explicit selection takes precedence over a stale environment setting.
        env["AEROBROWSE_NATIVE_BINARY"] = str(tmp_path / "missing")
        args += ["--native-binary", str(target)]
    else:
        env["AEROBROWSE_NATIVE_BINARY"] = str(target)
    with subprocess.Popen(
        args,
        cwd=ROOT,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as child:
        stdout, stderr = child.communicate("owned input\n", timeout=10)
        assert child.returncode == 7
        assert json.loads(stdout) == {
            "pid": child.pid,
            "args": ["native-mcp"],
            "input": "owned input",
            "marker": "preserved",
        }
        assert stderr.strip() == "runtime stderr"


def test_native_platform_guard(monkeypatch):
    from argparse import Namespace

    from aerobrowse import cli

    monkeypatch.setattr(cli.sys, "platform", "win32")
    with pytest.raises(SystemExit, match="NATIVE_PLATFORM_UNAVAILABLE"):
        cli.cmd_mcp(Namespace(engine="native", native_binary=None))
