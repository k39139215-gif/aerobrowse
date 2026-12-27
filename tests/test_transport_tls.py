import socket
import ssl
from concurrent.futures import ThreadPoolExecutor

from aerobrowse import security
from aerobrowse.security import NetworkPolicy, SafeTransport


def test_https_requests_reuse_verified_context_and_keep_destination_pinning(
    site, monkeypatch
):
    contexts = []
    wrapped = []
    factory = ssl.create_default_context

    class Context:
        def __init__(self):
            self.verifier = factory()

        def wrap_socket(self, sock, *, server_hostname, do_handshake_on_connect):
            wrapped.append((self, server_hostname, sock.getpeername()[0]))
            assert not do_handshake_on_connect
            return Socket(sock)

    class Socket:
        def __init__(self, sock):
            self.sock = sock

        def do_handshake(self):
            return None

        def __getattr__(self, name):
            return getattr(self.sock, name)

    def context_factory():
        context = Context()
        contexts.append(context)
        return context

    monkeypatch.setattr(security, "_tls_context", None)
    monkeypatch.setattr(ssl, "create_default_context", context_factory)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, *args: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))
        ],
    )
    transport = SafeTransport(NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    port = site.rsplit(":", 1)[1]
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = executor.map(
            transport.request,
            (f"https://{host}:{port}" for host in ("first.example", "second.example")),
        )
    for response in responses:
        assert response.status == 200
        assert b"Private service secret" in response.body

    assert len(contexts) == 1
    assert contexts[0].verifier.check_hostname
    assert contexts[0].verifier.verify_mode == ssl.CERT_REQUIRED
    assert len(wrapped) == 2
    assert all(context is contexts[0] for context, _, _ in wrapped)
    assert {(host, address) for _, host, address in wrapped} == {
        ("first.example", "127.0.0.1"),
        ("second.example", "127.0.0.1"),
    }


def test_plain_http_does_not_initialize_tls_context(site, monkeypatch):
    def unexpected_context():
        raise AssertionError("HTTP request initialized a TLS context")

    monkeypatch.setattr(security, "_tls_context", None)
    monkeypatch.setattr(ssl, "create_default_context", unexpected_context)
    transport = SafeTransport(NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    assert transport.request(site).status == 200
