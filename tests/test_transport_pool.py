from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from aerobrowse.errors import AeroError
from aerobrowse.security import Limits, NetworkPolicy, SafeTransport


def test_browser_connections_reuse_only_after_dns_validation_and_close_cleanly(
    monkeypatch,
):
    peers = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            peers.append(self.client_address)
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    policy = NetworkPolicy(allow_networks=("127.0.0.1/32",))
    transport = SafeTransport(policy)
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        assert transport._browser_request(url + "/first").body == b"OK"
        assert transport._browser_request(url + "/second").body == b"OK"
        assert peers[0] == peers[1]

        def denied(*args, **kwargs):
            raise AeroError("BLOCKED_DESTINATION", "changed policy")

        monkeypatch.setattr(policy, "validate", denied)
        with pytest.raises(AeroError, match="changed policy"):
            transport._browser_request(url + "/blocked")
        assert len(peers) == 2
    finally:
        transport.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert transport._connections == {}


@pytest.mark.parametrize("oversized", [False, True])
def test_gzip_response_is_decoded_with_decompressed_size_limit(oversized):
    import gzip

    body = b"A" * (4096 if oversized else 100)
    encoded = gzip.compress(body)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    transport = SafeTransport(
        NetworkPolicy(
            allow_networks=("127.0.0.1/32",), limits=Limits(response_bytes=512)
        )
    )
    try:
        if oversized:
            with pytest.raises(AeroError) as caught:
                transport.request(f"http://127.0.0.1:{server.server_port}")
            assert caught.value.code == "RESPONSE_TOO_LARGE"
        else:
            assert (
                transport.request(f"http://127.0.0.1:{server.server_port}").body == body
            )
    finally:
        transport.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
