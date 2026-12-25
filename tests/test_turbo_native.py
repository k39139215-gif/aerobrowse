from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from aerobrowse.security import NetworkPolicy
from aerobrowse.turbo import TurboEngine

_NATIVE_FLAG = "AEROBROWSE_EXPERIMENTAL_NATIVE_TURBO"


class _PageHandler(BaseHTTPRequestHandler):
    body = b"<!doctype html><title>Native parity</title><h1>Welcome</h1><a href='/next'>Continue</a>"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(self.body)))
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *_args):
        pass


@pytest.fixture
def page_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _PageHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_native_turbo_is_opt_in_and_missing_extension_uses_python(monkeypatch):
    from aerobrowse import turbo

    monkeypatch.setattr(turbo, "find_rust_binary", lambda: None)
    monkeypatch.delenv(_NATIVE_FLAG, raising=False)
    default_engine = TurboEngine()
    assert default_engine.backend == "python"
    default_engine.close()

    def unavailable(_allow_networks):
        raise ImportError("extension unavailable")

    monkeypatch.setattr(turbo, "NativeTurboWorker", unavailable)
    monkeypatch.setenv(_NATIVE_FLAG, "1")
    fallback_engine = TurboEngine()
    assert fallback_engine.backend == "python"
    fallback_engine.close()


def test_native_turbo_matches_python_and_preserves_network_policy(
    monkeypatch, page_url
):
    pytest.importorskip("aerobrowse._native")
    from aerobrowse import turbo

    monkeypatch.setattr(turbo, "find_rust_binary", lambda: None)
    policy = NetworkPolicy(allow_networks=("127.0.0.1/32",))
    monkeypatch.delenv(_NATIVE_FLAG, raising=False)
    python_engine = TurboEngine(policy=policy)
    assert python_engine.backend == "python"
    python_result = python_engine.fetch(page_url)
    python_engine.close()

    monkeypatch.setenv(_NATIVE_FLAG, "1")
    native_engine = TurboEngine(policy=policy)
    assert native_engine.backend == "rust-native"
    native_result = native_engine.fetch(page_url)
    native_engine.close()

    for key in ("success", "status_code", "url", "title", "markdown", "actions"):
        assert native_result[key] == python_result[key]

    blocked_policy = NetworkPolicy()
    monkeypatch.delenv(_NATIVE_FLAG)
    blocked_python = TurboEngine(policy=blocked_policy)
    assert blocked_python.backend == "python"
    python_error = blocked_python.fetch(page_url)
    blocked_python.close()

    monkeypatch.setenv(_NATIVE_FLAG, "1")
    blocked_native = TurboEngine(policy=blocked_policy)
    assert blocked_native.backend == "rust-native"
    native_error = blocked_native.fetch(page_url)
    blocked_native.close()
    assert python_error["error"]["code"] == "BLOCKED_DESTINATION"
    assert native_error["error"]["code"] == "BLOCKED_DESTINATION"
