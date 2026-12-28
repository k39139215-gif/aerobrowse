"""Owned, offline checks for broker admission, pinning and static document types."""

import asyncio
import os
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from aerobrowse import TurboEngine, websocket_broker
from aerobrowse.errors import AeroError
from aerobrowse.security import Destination, Limits, NetworkPolicy, SafeTransport
from aerobrowse.turbo import RustTurboWorker

LOCAL = ("127.0.0.1/32",)


@pytest.mark.parametrize(
    "frame_url",
    [
        "https://foreign.example",
        "https://page.example:8443",
        "http://page.example",
        "about:blank",
        "data:text/html,frame",
    ],
)
def test_foreign_or_opaque_frame_cannot_upgrade_to_page_origin(monkeypatch, frame_url):
    # Playwright reports only the target URL for a socket from the embedded frame.
    # Use the real route handler with inert page and socket doubles. No network I/O.
    page = Mock(url="https://page.example/account")
    page.frames = [SimpleNamespace(url=page.url), SimpleNamespace(url=frame_url)]
    route = SimpleNamespace(url="wss://page.example/feed", protocols=[], _impl_obj=None)
    ws = Mock(close=AsyncMock())
    monkeypatch.setattr(websocket_broker, "AsyncWebSocketRoute", lambda _: ws)
    policy = Mock()
    policy.validate.side_effect = AeroError(
        "BLOCKED_DESTINATION", "Unexpected network access"
    )
    broker = websocket_broker.WebSocketBroker(SimpleNamespace(policy=policy))
    asyncio.run(broker.route(route, page))
    ws.close.assert_awaited_once()
    policy.validate.assert_not_called()
    assert not broker.tasks


def test_eight_parallel_lookups_share_four_slow_dns_slots(monkeypatch):
    start = threading.Barrier(8)
    wave = threading.Barrier(4)

    def slow_dns(host, port, *_):
        wave.wait(timeout=4)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", slow_dns)
    policy = NetworkPolicy(allow_networks=LOCAL, limits=Limits(timeout=6))

    def lookup(i):
        start.wait(timeout=4)
        return policy.validate(f"http://test{i}.example/").addresses

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(lookup, range(8))) == [("127.0.0.1",)] * 8


def test_saturated_dns_wait_is_bounded(monkeypatch):
    from aerobrowse import security

    slots = threading.BoundedSemaphore(1)
    slots.acquire()
    monkeypatch.setattr(security, "_dns_slots", slots)
    with pytest.raises(AeroError) as exc:
        NetworkPolicy().validate("https://test.example", timeout=0.02)
    assert exc.value.code == "DNS_BUSY"
    slots.release()


def test_dial_retries_validated_ipv4_in_dns_order_without_resolving_again(
    site, monkeypatch
):
    observed = []

    def dns(host, port, *_):
        return [
            (
                socket.AF_INET6 if ":" in ip else socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                (ip, port),
            )
            for ip in ["::1", "127.0.0.2", "127.0.0.2", "127.0.0.1"]
        ]

    resolver = Mock(side_effect=dns)
    monkeypatch.setattr(socket, "getaddrinfo", resolver)
    connect = socket.socket.connect

    def recorded(sock, address):
        observed.append(address[0])
        if address[0] != "127.0.0.1":
            raise ConnectionRefusedError
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", recorded)
    policy = NetworkPolicy(allow_networks=("127.0.0.0/8", "::1/128"))
    with closing(SafeTransport(policy)) as transport:
        response = transport.request(site.replace("127.0.0.1", "test.example"))
    assert response.status == 200
    assert observed == ["127.0.0.2", "127.0.0.1"]
    resolver.assert_called_once()


@pytest.fixture(scope="module")
def documents():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            kind, data = {
                "/pdf": ("Application/PDF; version=1.7", b"%PDF-1.7 fake"),
                "/binary": ("application/octet-stream", b"binary"),
                "/image": ("image/png", b"image"),
                "/no-type": (None, b"%PDF-1.7 fake"),
                "/plain": ("text/plain; charset=utf-8", b"Text"),
                "/html": ("application/xhtml+xml", b"<p>Text</p>"),
                "/json": ("application/json", b'{"text":"Text"}'),
            }[self.path]
            self.send_response(200)
            if kind:
                self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(5)


@pytest.mark.usefixtures("python_turbo")
@pytest.mark.parametrize(
    "path", ["pdf", "binary", "image", "no-type", "plain", "html", "json"]
)
def test_turbo_accepts_only_text_documents(documents, path, monkeypatch):
    monkeypatch.delenv("AEROBROWSE_EXPERIMENTAL_NATIVE_TURBO", raising=False)
    with closing(TurboEngine(policy=NetworkPolicy(allow_networks=LOCAL))) as engine:
        assert engine.backend == "python"
        result = engine.fetch(documents + "/" + path)
    if path in ("plain", "html", "json"):
        assert result["success"] and "Text" in result["markdown"]
    else:
        assert not result["success"] and not result["markdown"]
        assert result["error"]["code"] == "UNSUPPORTED_CONTENT_TYPE"


@pytest.mark.asyncio
async def test_websocket_dial_closes_failed_socket_before_using_next_pin(monkeypatch):
    target = Destination(
        "https://test.example/",
        "test.example",
        443,
        "https",
        ("127.0.0.2", "127.0.0.1"),
    )
    first, second = Mock(), Mock()
    connect = AsyncMock(side_effect=[ConnectionRefusedError(), None])
    monkeypatch.setattr(asyncio.get_running_loop(), "sock_connect", connect)
    with monkeypatch.context() as patch:
        patch.setattr(
            websocket_broker.socket, "socket", Mock(side_effect=[first, second])
        )
        assert await websocket_broker._dial(target) is second
    assert [call.args[1] for call in connect.await_args_list] == [
        (ip, 443) for ip in target.addresses
    ]
    first.close.assert_called_once()
    second.close.assert_not_called()


@pytest.mark.native_contract
def test_rust_session_rejects_binary_and_remains_usable(documents):
    binary = os.environ.get("AEROBROWSE_NATIVE_BINARY")
    if not binary:
        pytest.skip("Requires the Rust CLI")
    with closing(RustTurboWorker(binary, LOCAL)) as rust:
        for path in ["pdf", "image", "binary", "no-type"]:
            result = rust.fetch(documents + "/" + path)
            assert not result["success"]
            assert result["error"]["code"] == "UNSUPPORTED_CONTENT_TYPE"
        for path in ["html", "plain", "json"]:
            assert rust.fetch(documents + "/" + path)["success"]
