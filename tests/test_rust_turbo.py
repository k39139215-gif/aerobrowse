import os
import subprocess
import sys
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

from aerobrowse.sdk import AeroBrowser as PublicAeroBrowser
from aerobrowse.security import NetworkPolicy
from aerobrowse.turbo import TurboEngine, _rust_result


class FakeRustWorker:
    starts = 0
    calls: ClassVar[list[tuple[str, dict[str, str] | None]]] = []

    def __init__(self, binary, allow_networks=(), *, timeout):
        type(self).starts += 1
        self.binary = binary
        self.allow_networks = allow_networks

    def fetch(self, url, headers=None):
        type(self).calls.append((url, headers))
        return {
            "success": True,
            "result": {
                "pruned": {
                    "title": "Rust page",
                    "markdown": "Hello from Rust",
                    "actions": [],
                    "tables": [],
                    "original_chars": 20,
                    "pruned_chars": 15,
                    "character_reduction_pct": 25.0,
                    "original_tokens": 4,
                    "extracted_tokens": 3,
                    "token_reduction_pct": 25.0,
                    "tokenizer": "tiktoken-rs/0.12.1:cl100k_base",
                    "limitations": [],
                    "needs_fidelity": False,
                },
                "elapsed_ms": 4,
                "needs_fidelity": False,
                "url": url,
                "status_code": 200,
            },
        }

    def close(self):
        return None


def test_turbo_uses_one_persistent_rust_worker_when_configured(monkeypatch, site):
    FakeRustWorker.starts = 0
    FakeRustWorker.calls = []
    monkeypatch.setenv("AEROBROWSE_RUST_TURBO_BINARY", "/owned/aerobrowse")
    monkeypatch.setattr(
        "aerobrowse.turbo.find_rust_binary", lambda: "/owned/aerobrowse"
    )
    monkeypatch.setattr("aerobrowse.turbo.RustTurboWorker", FakeRustWorker)

    engine = TurboEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    first = engine.fetch(site + "/first", headers={"Accept": "text/html"})
    second = engine.fetch(site + "/second")

    assert engine.backend == "rust"
    assert first["engine"] == "turbo"
    assert second["engine"] == "turbo"
    assert FakeRustWorker.starts == 1
    assert FakeRustWorker.calls == [
        (site + "/first", {"Accept": "text/html"}),
        (site + "/second", None),
    ]
    engine.close()


def test_supervised_rust_fetch_leaves_output_tokenizer_to_parent(monkeypatch):
    from aerobrowse import tokens
    from aerobrowse.engine import AeroBrowser
    from aerobrowse.runtime import _execute

    monkeypatch.setattr(
        "aerobrowse.turbo.find_rust_binary", lambda: "/owned/aerobrowse"
    )
    monkeypatch.setattr("aerobrowse.turbo.RustTurboWorker", FakeRustWorker)
    starts = []
    original = threading.Thread.start

    def record_start(thread):
        if thread.name == "aero-tokenizer":
            starts.append(thread)
            return
        original(thread)

    tokens.encoding.cache_clear()
    monkeypatch.setattr(threading.Thread, "start", record_start)
    with AeroBrowser() as browser:
        page = _execute(browser, "navigate", ["https://example.org/"], {}, True)
    assert page["success"] and page["extracted_tokens"] == 3
    assert "serialized_output" not in page and not starts
    assert tokens.encoding.cache_info().currsize == 0
    final = tokens.finish_response(page, "request", "session")
    assert (
        final["serialized_output"] == tokens.measure_output(final)["serialized_output"]
    )


def test_rust_worker_error_preserves_tokenizer_error(monkeypatch, site):
    class FailedWorker(FakeRustWorker):
        def fetch(self, url, headers=None):
            return {
                "success": False,
                "error": {"code": "TOKENIZER_ERROR", "message": "Operation failed"},
            }

    monkeypatch.setenv("AEROBROWSE_RUST_TURBO_BINARY", "/owned/aerobrowse")
    monkeypatch.setattr(
        "aerobrowse.turbo.find_rust_binary", lambda: "/owned/aerobrowse"
    )
    monkeypatch.setattr("aerobrowse.turbo.RustTurboWorker", FailedWorker)
    with closing(TurboEngine()) as engine:
        result = engine.fetch(site)

    assert result["error"]["code"] == "TOKENIZER_ERROR"
    assert "extracted_tokens" not in result


def test_missing_rust_binary_explicitly_falls_back_to_python(monkeypatch):
    monkeypatch.setenv("AEROBROWSE_RUST_TURBO_BINARY", "/missing/aerobrowse")
    monkeypatch.setattr("aerobrowse.turbo.find_rust_binary", lambda: None)
    engine = TurboEngine()

    assert engine.backend == "python"
    engine.close()


def test_rust_result_preserves_python_static_action_and_quality_contract():
    result = _rust_result(
        {
            "success": True,
            "result": {
                "url": "https://example.com/path",
                "status_code": 200,
                "needs_fidelity": False,
                "pruned": {
                    "title": "Example",
                    "markdown": "Body",
                    "actions": [
                        {
                            "id": 1,
                            "tag": "button",
                            "label": "Submit",
                            "role": "button",
                            "input_type": "submit",
                            "href": None,
                            "name": "send",
                            "disabled": True,
                            "required": True,
                            "readonly": False,
                        }
                    ],
                    "limitations": ["backend detail"],
                    "original_chars": 10,
                    "pruned_chars": 4,
                    "character_reduction_pct": 60.0,
                    "original_tokens": 3,
                    "extracted_tokens": 1,
                    "token_reduction_pct": 66.67,
                    "tokenizer": "tiktoken-rs/0.12.1:cl100k_base",
                    "needs_fidelity": False,
                    "static_incomplete_reasons": [],
                },
            },
        }
    )

    assert result["actions"] == [
        {
            "id": "1",
            "tag": "button",
            "element_type": "button",
            "label": "Submit",
            "accessible_name": "Submit",
            "role": "button",
            "input_type": "submit",
            "value": None,
            "disabled": True,
            "visible": None,
            "generation": None,
            "href": "",
            "name": "send",
            "attributes": {"required": True, "readonly": False},
            "executable": False,
        }
    ]
    assert "limitations" not in result
    assert result["quality"]["node_count"] == 0
    assert result["quality"]["empty_content"] is False
    assert result["character_reduction_pct"] == 60.0
    assert result["reduction_pct"] == 66.67


def test_rust_worker_receives_only_required_environment(monkeypatch):
    captured = {}

    class FakeProcess:
        stdin = None
        stdout = None

    def launch(*args, **kwargs):
        captured.update(kwargs)
        return FakeProcess()

    monkeypatch.setenv("SECRET_API_TOKEN", "never-forward")
    monkeypatch.setenv("PATH", "/controlled/bin")
    monkeypatch.setattr(subprocess, "Popen", launch)
    from aerobrowse.turbo import RustTurboWorker

    RustTurboWorker("/owned/aerobrowse", ("127.0.0.1/32",))

    assert captured["env"]["PATH"] == "/controlled/bin"
    assert captured["env"]["AEROBROWSE_ALLOW_NETWORKS"] == "127.0.0.1/32"
    assert "SECRET_API_TOKEN" not in captured["env"]


@pytest.mark.skipif(
    sys.platform != "linux", reason="the release binary in this gate is Linux"
)
def test_real_rust_core_default_path_uses_persistent_session(monkeypatch):
    binary = os.environ.get("AEROBROWSE_RUST_TURBO_BINARY") or (
        Path(__file__).resolve().parents[1]
        / "rust_core"
        / "target"
        / "release"
        / "aerobrowse"
    )
    if not Path(binary).is_file():
        pytest.skip("release Rust binary is not built in this checkout")
    requests = []
    observed_headers = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            observed_headers.append(self.headers.get("Accept"))
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            body = b"<html><head><title>Rust fixture</title></head><body><main><h1>Persistent Rust fetch</h1><button aria-label='safe'>Go</button></main></body></html>"
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("AEROBROWSE_RUST_TURBO_BINARY", str(binary))
    engine = TurboEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    try:
        assert engine.backend == "rust"
        first = engine.fetch(
            f"http://127.0.0.1:{server.server_port}/one",
            headers={"Accept": "text/plain", "Authorization": "must-not-pass"},
        )
        second = engine.fetch(f"http://127.0.0.1:{server.server_port}/two")
        assert first["success"] and second["success"]
        assert engine.backend == "rust"
        assert first["engine"] == second["engine"] == "turbo"
        assert first["title"] == "Rust fixture"
        assert "Persistent Rust fetch" in first["markdown"]
        assert requests == ["/one", "/two"]
        assert observed_headers[0] == "text/plain"
        assert first["extracted_tokens"] > 0
        assert first["serialized_output"]["tokens"] > 0
    finally:
        engine.close()
        server.shutdown()
        server.server_close()
        thread.join(5)


@pytest.mark.skipif(
    sys.platform != "linux", reason="the Rust core is a Linux executable"
)
def test_public_sdk_static_fetch_uses_rust_child_process(monkeypatch, site):
    binary = os.environ.get("AEROBROWSE_RUST_TURBO_BINARY")
    if not binary or not Path(binary).is_file():
        pytest.skip("set AEROBROWSE_RUST_TURBO_BINARY to the release Rust executable")
    monkeypatch.setenv("AEROBROWSE_RUST_TURBO_BINARY", binary)

    with PublicAeroBrowser(
        default_mode="turbo",
        policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
    ) as browser:
        result = browser.fetch(site + "/form")
        assert result["success"] and result["engine"] == "turbo"
        children = [
            process
            for process in __import__("psutil")
            .Process(browser._worker.pid)
            .children(recursive=True)
            if "turbo-session" in " ".join(process.cmdline())
        ]
        assert len(children) == 1


@pytest.mark.parametrize("stage", ["partial-response", "blocked-write"])
def test_stalled_rust_worker_is_reaped_without_replaying_the_request(
    monkeypatch, stage
):
    import time

    from aerobrowse.security import Limits

    launch = subprocess.Popen
    # The subprocess exits independently so removal of the watchdog cannot hang CI.
    script = "import sys, time; "
    if stage == "partial-response":
        script += (
            "sys.stdin.buffer.readline(); sys.stdout.write('{'); sys.stdout.flush(); "
        )
    script += "time.sleep(3)"
    children = []

    def stalled(args, **kwargs):
        child = launch([sys.executable, "-u", "-c", script], **kwargs)
        children.append(child)
        return child

    def unexpected_request(*args, **kwargs):
        pytest.fail("a timed-out request must not be retried")

    monkeypatch.delenv("AEROBROWSE_EXPERIMENTAL_NATIVE_TURBO", raising=False)
    monkeypatch.setattr("aerobrowse.turbo.find_rust_binary", lambda: "owned-fixture")
    monkeypatch.setattr(subprocess, "Popen", stalled)
    with closing(
        TurboEngine(policy=NetworkPolicy(limits=Limits(timeout=0.3)))
    ) as engine:
        monkeypatch.setattr(engine.transport, "request", unexpected_request)
        headers = {"Accept": "x" * (1024 * 1024)} if stage == "blocked-write" else {}
        start = time.monotonic()
        reply = engine.fetch("https://fixture.example/", headers=headers)
        assert time.monotonic() - start < 2
        assert not reply["success"] and reply["error"]["code"] == "TIMEOUT"
        assert len(children) == 1 and children[0].poll() is not None
        assert children[0].stdin.closed and children[0].stdout.closed
