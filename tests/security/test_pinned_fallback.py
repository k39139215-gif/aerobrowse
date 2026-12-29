"""Only a failed TCP connection can move to a different validated address."""

import asyncio
import socket
import ssl
from contextlib import closing
from unittest.mock import Mock

import pytest

from aerobrowse import security, websocket_broker
from aerobrowse.errors import AeroError
from aerobrowse.security import Destination, NetworkPolicy, SafeTransport


@pytest.fixture
def policy(monkeypatch):
    answers = ("::1", "127.0.0.2", "127.0.0.2", "127.0.0.1")
    lookup = Mock(return_value=answers)
    monkeypatch.setattr(NetworkPolicy, "_resolve", staticmethod(lookup))
    yield NetworkPolicy(allow_networks=("127.0.0.0/8", "::1/128"))
    lookup.assert_called_once()


def test_http_uses_ipv4_in_dns_order_and_does_not_resolve_again(
    site, policy, monkeypatch
):
    attempts = []
    connect = socket.socket.connect

    def dial(sock, address):
        attempts.append((sock, address[0]))
        if address[0] != "127.0.0.1":
            raise ConnectionRefusedError
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", dial)
    with closing(SafeTransport(policy)) as transport:
        response = transport.request(site.replace("127.0.0.1", "host.example"))
    assert response.status == 200
    assert [ip for _, ip in attempts] == ["127.0.0.2", "127.0.0.1"]
    assert all(sock.fileno() == -1 for sock, _ in attempts)


@pytest.mark.asyncio
async def test_websocket_tries_all_pins_and_releases_failed_sockets(
    policy, monkeypatch
):
    attempts = []

    async def dial(sock, address):
        attempts.append((sock, address[0]))
        if address[0] != "::1":
            raise ConnectionRefusedError

    monkeypatch.setattr(asyncio.get_running_loop(), "sock_connect", dial)
    target = policy.validate("https://host.example")
    with closing(await websocket_broker._dial(target)) as connected:
        assert connected.fileno() != -1
        assert connected.family == socket.AF_INET6
        assert [ip for _, ip in attempts] == ["127.0.0.2", "127.0.0.1", "::1"]
        assert all(sock.fileno() == -1 for sock, _ in attempts[:-1])


@pytest.mark.parametrize("tls", [False, True])
def test_no_fallback_after_tcp_connect_even_on_failure(policy, monkeypatch, tls):
    dials = []
    sends = []

    def dial(sock, address):
        dials.append(address)

    def send(sock, body):
        sends.append(body)
        raise BrokenPipeError

    monkeypatch.setattr(socket.socket, "connect", dial)
    monkeypatch.setattr(socket.socket, "sendall", send)
    with closing(SafeTransport(policy)) as transport:
        context = Mock()
        context.wrap_socket.side_effect = ssl.SSLError("TLS refused")
        transport._tls_context = context
        with pytest.raises(AeroError) as error:
            transport.request(
                ("https" if tls else "http") + "://host.example/submit",
                method="POST",
                body=b"once",
            )
    assert error.value.code == "NETWORK_ERROR"
    assert len(dials) == 1
    assert len(sends) == int(not tls)
    assert context.wrap_socket.call_count == int(tls)


def test_slow_tcp_attempt_reserves_time_for_remaining_pins(monkeypatch):
    target = Destination(
        "http://host.example/", "host.example", 80, "http", ("127.0.0.2", "127.0.0.1")
    )
    clock = [10.0]
    timeouts = []

    def timeout(sock, address):
        timeouts.append(sock.gettimeout())
        clock[0] += sock.gettimeout()
        raise TimeoutError

    monkeypatch.setattr(security, "time", Mock(monotonic=lambda: clock[0]))
    monkeypatch.setattr(socket.socket, "connect", timeout)
    with pytest.raises(TimeoutError):
        security._PinnedConnection(target, 2).connect()
    assert len(timeouts) == 2 and sum(timeouts) <= 2


@pytest.mark.asyncio
async def test_websocket_cancellation_does_not_retry(monkeypatch, policy):
    sockets = []

    async def cancel(sock, address):
        sockets.append(sock)
        raise asyncio.CancelledError

    monkeypatch.setattr(asyncio.get_running_loop(), "sock_connect", cancel)
    with pytest.raises(asyncio.CancelledError):
        await websocket_broker._dial(policy.validate("https://host.example"))
    assert len(sockets) == 1 and sockets[0].fileno() == -1
