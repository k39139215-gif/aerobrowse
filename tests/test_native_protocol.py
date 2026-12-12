"""Real native MCP pipe, cancellation and descendant cleanup regressions."""

import json
import os
import queue
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psutil
import pytest
from playwright.sync_api import sync_playwright

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(sys.platform != "linux", reason="native Linux runtime"),
]


class Peer:
    def __init__(self, initialize=True, mode="native-mcp"):
        binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
        if not binary and os.environ.get("AEROBROWSE_NATIVE_REQUIRED") == "1":
            pytest.fail("required compiled native executable is missing")
        if not binary:
            pytest.skip("compiled native executable required")
        with sync_playwright() as playwright:
            browser = os.environ.get(
                "AEROBROWSE_TEST_CHROMIUM", playwright.chromium.executable_path
            )
        self.process = subprocess.Popen(
            [binary, mode],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={
                **os.environ,
                "AEROBROWSE_CHROMIUM": browser,
                "AEROBROWSE_NATIVE_ALLOW_NETWORKS": "127.0.0.1/32",
            },
        )
        self.output = queue.Queue()

        def read():
            for line in self.process.stdout:
                self.output.put(json.loads(line))

        self.reader = threading.Thread(target=read, daemon=True)
        self.reader.start()
        if not initialize:
            return
        self.send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "native-regression", "version": "1"},
                },
            }
        )
        assert self.receive()["id"] == 1
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def raw(self, value):
        self.process.stdin.write(value)
        self.process.stdin.flush()

    def send(self, value):
        self.raw(json.dumps(value).encode() + b"\n")

    def call(self, request_id, name, arguments):
        self.send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )

    def receive(self, timeout=15):
        return self.output.get(timeout=timeout)

    def close(self):
        if self.process.poll() is None:
            if not self.process.stdin.closed:
                self.process.stdin.close()
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=8)
        self.reader.join(timeout=1)
        self.process.stdout.close()


@pytest.fixture
def peer():
    value = Peer()
    try:
        yield value
    finally:
        value.close()


def test_native_partial_frame_has_absolute_deadline(peer):
    peer.raw(b"{")
    began = time.monotonic()
    for _ in range(4):
        time.sleep(2.6)
        if peer.process.poll() is not None:
            break
        try:
            peer.raw(b" ")
        except BrokenPipeError:
            break
    peer.process.wait(timeout=3)
    assert time.monotonic() - began < 13


def test_native_oversized_unterminated_frame_closes(peer):
    peer.raw(b"x" * (8 * 1024 * 1024 + 1))
    peer.process.wait(timeout=3)


@pytest.mark.parametrize("frame_size", [524289, 8 * 1024 * 1024])
def test_native_accepts_bounded_large_frame_and_next_request(peer, frame_size):
    request = json.dumps({"jsonrpc": "2.0", "id": 98, "method": "ping"}).encode()
    peer.raw(request + b" " * (frame_size - len(request) - 1) + b"\n")
    assert peer.receive()["id"] == 98
    peer.send({"jsonrpc": "2.0", "id": 99, "method": "ping"})
    assert peer.receive()["id"] == 99


def test_native_session_accepts_full_frame_and_rejects_overflow():
    peer = Peer(initialize=False, mode="native-session")
    try:
        request = json.dumps({"id": 98, "operation": "close"}).encode()
        limit = 8 * 1024 * 1024
        peer.raw(request + b" " * (limit - len(request) - 1) + b"\n")
        assert peer.receive() == {"id": 98, "success": True}
        peer.send({"id": 99, "operation": "close"})
        assert peer.receive() == {"id": 99, "success": True}
        peer.raw(b"x" * (limit + 1))
        peer.process.wait(timeout=3)
    finally:
        peer.close()


def test_native_pipelined_calls_keep_ids(peer):
    for i in range(10, 42):
        peer.call(i, "browser_capabilities", {})
    responses = [peer.receive() for _ in range(32)]
    assert {r["id"] for r in responses} == set(range(10, 42))
    assert all(r["result"]["structuredContent"]["success"] for r in responses)
    assert all(
        r["result"]["structuredContent"]["transfer_file_limit_bytes"]
        == 16 * 1024 * 1024
        for r in responses
    )


def test_native_cancel_navigation_then_recover_and_eof_cleanup(peer):
    started = threading.Event()
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/hold":
                started.set()
                release.wait(timeout=10)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            try:
                self.wfile.write(b"<title>Recovery</title><h1>Recovered</h1>")
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        peer.call(9, "browser_navigate", {"url": url + "/ready", "compact": True})
        sid = peer.receive()["result"]["structuredContent"]["session_id"]
        peer.call(
            2,
            "browser_navigate",
            {"session_id": sid, "url": url + "/hold", "compact": True},
        )
        assert started.wait(timeout=10)
        children = psutil.Process(peer.process.pid).children(recursive=True)
        assert children
        peer.send(
            {
                "jsonrpc": "2.0",
                "method": "notifications/cancelled",
                "params": {"requestId": 2, "reason": "test"},
            }
        )
        peer.send({"jsonrpc": "2.0", "id": 3, "method": "ping"})
        reply = peer.receive()
        assert reply["id"] == 3 and "result" in reply, reply
        # The SDK suppresses responses for cancelled requests. Verify cleanup directly.
        deadline = time.monotonic() + 5
        while (
            any(p.is_running() and p.status() != psutil.STATUS_ZOMBIE for p in children)
            and time.monotonic() < deadline
        ):
            time.sleep(0.05)
        assert all(
            not p.is_running() or p.status() == psutil.STATUS_ZOMBIE for p in children
        )
        release.set()
        peer.call(
            4,
            "browser_navigate",
            {"session_id": sid, "url": url + "/ready", "compact": True},
        )
        recovered = peer.receive()["result"]["structuredContent"]
        assert recovered["success"] and "Recovered" in recovered["markdown"], recovered
        descendants = psutil.Process(peer.process.pid).children(recursive=True)
        peer.process.stdin.close()
        peer.process.wait(timeout=8)
        deadline = time.monotonic() + 5
        while (
            any(
                p.is_running() and p.status() != psutil.STATUS_ZOMBIE
                for p in descendants
            )
            and time.monotonic() < deadline
        ):
            time.sleep(0.05)
        assert all(
            not p.is_running() or p.status() == psutil.STATUS_ZOMBIE
            for p in descendants
        )
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize("payload", [b"{\n", b"\xff\n", b"[]\n"])
def test_native_malformed_frame_does_not_break_next_request(peer, payload):
    peer.raw(payload)
    peer.send({"jsonrpc": "2.0", "id": 99, "method": "ping"})
    reply = peer.receive()
    if reply.get("id") != 99:
        assert "error" in reply, reply
        reply = peer.receive()
    assert reply["id"] == 99 and "result" in reply, reply


def test_native_incomplete_handshake_has_frame_deadline():
    peer = Peer(initialize=False)
    try:
        peer.raw(b"{")
        peer.process.wait(timeout=13)
    finally:
        peer.close()


def test_native_idle_connection_accepts_request_after_frame_deadline(peer):
    time.sleep(10.5)
    peer.send({"jsonrpc": "2.0", "id": 99, "method": "ping"})
    assert peer.receive()["id"] == 99
