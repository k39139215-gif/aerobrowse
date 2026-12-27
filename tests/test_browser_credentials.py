"""Real HTTP broker regressions; fixture credentials never leave the fixture."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest

from aerobrowse.errors import AeroError
from aerobrowse.security import NetworkPolicy, Response, SafeTransport


@contextmanager
def credential_server():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append(dict(self.headers))
            redirect = urlsplit(self.path).path == "/redirect"
            self.send_response(
                302 if redirect or self.path == "/blocked-redirect" else 200
            )
            if self.path == "/oversized-cookie":
                self.send_header("Set-Cookie", "oversized=" + "x" * 16385)
                self.end_headers()
                return
            if self.path == "/folded-cookie":
                self.send_header("Set-Cookie", "folded=value\r\n injected=second")
                self.end_headers()
                return
            if redirect:
                target = parse_qs(urlsplit(self.path).query).get(
                    "to", ["/destination"]
                )[0]
                self.send_header("Location", target)
            if self.path == "/blocked-redirect":
                self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
            self.send_header(
                "Set-Cookie", "session=fixture; HttpOnly; SameSite=Strict; Path=/"
            )
            self.send_header("Set-Cookie", "scoped=second; Path=/private")
            self.send_header("Authorization", "Bearer fixture-response-secret")
            self.send_header("Proxy-Authorization", "fixture-proxy-secret")
            self.end_headers()
            self.wfile.write(b"<h1>Fixture</h1>")

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", received
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def credential_site():
    with credential_server() as site:
        yield site


def transport():
    return SafeTransport(NetworkPolicy(allow_networks=("127.0.0.1/32",)))


def test_public_transport_does_not_retain_or_forward_credentials(credential_site):
    url, received = credential_site
    response = transport().request(
        url, headers={"Cookie": "session=fixture", "Authorization": "Bearer fixture"}
    )
    assert not any(k.lower() in {"cookie", "authorization"} for k in received[0])
    assert "set-cookie" not in response.headers
    assert not response.set_cookies


def test_browser_transport_preserves_repeated_cookies_only_for_browser(credential_site):
    url, received = credential_site
    response = transport()._browser_request(
        url,
        headers={
            "Cookie": "session=fixture",
            "Origin": url,
            "Authorization": "Bearer must-not-forward",
            "Host": "169.254.169.254",
            "Proxy-Authorization": "must-not-forward",
        },
    )
    assert received[0]["Cookie"] == "session=fixture"
    assert received[0]["Origin"] == url
    assert received[0]["Host"] == url.removeprefix("http://")
    assert "Authorization" not in received[0]
    assert "Proxy-Authorization" not in received[0]
    assert response.set_cookies == (
        "session=fixture; HttpOnly; SameSite=Strict; Path=/",
        "scoped=second; Path=/private",
    )
    assert "fixture" not in repr(response)
    assert "set-cookie" not in response.headers


def test_browser_transport_never_follows_redirect_with_cookie(credential_site):
    url, received = credential_site
    response = transport()._browser_request(
        url + "/redirect", headers={"Cookie": "secret=x"}
    )
    assert response.status == 302
    assert response.headers["location"] == url + "/destination"
    assert len(received) == 1
    assert len(response.set_cookies) == 2


def test_browser_cookie_header_injection_fails_before_connection(credential_site):
    url, received = credential_site
    with pytest.raises(AeroError) as error:
        transport()._browser_request(url, headers={"Cookie": "x=y\r\nHost: evil"})
    assert error.value.code == "INVALID_REQUEST"
    assert received == []


def test_browser_transport_retains_network_restrictions():
    with pytest.raises(AeroError) as error:
        SafeTransport()._browser_request(
            "http://169.254.169.254", headers={"Cookie": "x=y"}
        )
    assert error.value.code == "BLOCKED_DESTINATION"


def test_browser_rejects_metadata_redirect_before_returning_cookies(credential_site):
    url, received = credential_site
    with pytest.raises(AeroError) as error:
        transport()._browser_request(
            url + "/blocked-redirect", headers={"Cookie": "x=y"}
        )
    assert error.value.code == "BLOCKED_DESTINATION"
    assert len(received) == 1


@pytest.mark.parametrize("path", ["/oversized-cookie", "/folded-cookie"])
def test_browser_rejects_unbounded_or_folded_cookie_responses(credential_site, path):
    url, received = credential_site
    with pytest.raises(AeroError) as error:
        transport()._browser_request(url + path)
    assert error.value.code == "INVALID_RESPONSE"
    assert len(received) == 1


def test_configured_authorization_is_browser_only_and_never_returned(credential_site):
    url, received = credential_site
    with_transport = transport()
    credential = "Bearer fixture-configured-secret"
    configured = with_transport.authorization(url + "/", credential)
    assert configured == {"success": True, "origin": url, "configured": True}
    response = with_transport._browser_request(
        url + "/private",
        headers={"Authorization": "Bearer page-value", "Proxy-Authorization": "proxy"},
    )
    assert received[-1]["Authorization"] == credential
    assert "Proxy-Authorization" not in received[-1]
    assert "authorization" not in response.headers
    assert "proxy-authorization" not in response.headers
    assert credential not in repr(response) + repr(configured)
    with_transport.request(url)
    assert "Authorization" not in received[-1]
    transport()._browser_request(url)
    assert "Authorization" not in received[-1]
    with_transport.close()


def test_authorization_retains_same_origin_redirect_and_omits_other_port(
    credential_site,
):
    url, received = credential_site
    with_transport = transport()
    with_transport.authorization(url, "Bearer fixture-scoped-secret")
    response = with_transport._browser_request(url + "/redirect")
    assert len(received) == 1
    with_transport._browser_request(response.headers["location"])
    assert all(
        item["Authorization"] == "Bearer fixture-scoped-secret" for item in received
    )
    with credential_server() as (other_origin, other_received):
        response = with_transport._browser_request(url + "/redirect?to=" + other_origin)
        assert response.headers["location"] == other_origin + "/"
        with_transport._browser_request(
            response.headers["location"], headers={"Authorization": "Bearer page-value"}
        )
        assert "Authorization" not in other_received[-1]
    with_transport.close()


def test_authorization_replacement_clearing_and_close(credential_site):
    url, received = credential_site
    with_transport = transport()
    other_origin = "http://127.0.0.1:1"
    with_transport.authorization(url, "Bearer first")
    with_transport.authorization(other_origin, "Bearer second")
    with_transport._browser_request(url)
    assert "Authorization" not in received[-1]
    with_transport.authorization(url, "Bearer third")
    cleared = with_transport.authorization(other_origin)
    assert cleared == {"success": True, "origin": other_origin, "configured": False}
    with_transport._browser_request(url)
    assert received[-1]["Authorization"] == "Bearer third"
    with_transport.authorization(url)
    with_transport._browser_request(url)
    assert "Authorization" not in received[-1]
    with_transport.authorization(url, "Bearer fourth")
    with_transport.close()
    with_transport._browser_request(url)
    assert "Authorization" not in received[-1]


@pytest.mark.parametrize("suffix", ["/private", "?query=secret", "?", "#fragment", "#"])
def test_authorization_requires_an_origin(credential_site, suffix):
    url, received = credential_site
    with pytest.raises(AeroError) as error:
        transport().authorization(url + suffix, "Bearer fixture-secret")
    assert error.value.code == "INVALID_ARGUMENT"
    assert "fixture-secret" not in str(error.value)
    assert received == []


@pytest.mark.parametrize(
    "credential",
    [
        "",
        "x" * 8193,
        "Bearer \tvalue",
        "Bearer \r\nvalue",
        "Bearer \x00value",
        "Bearer \x7fvalue",
        "Bearer évalue",
        7,
    ],
)
def test_authorization_rejects_invalid_values_without_echo(credential_site, credential):
    url, received = credential_site
    with pytest.raises(AeroError) as error:
        transport().authorization(url, credential)
    assert error.value.code == "INVALID_ARGUMENT"
    assert str(error.value) == "Authorization value is invalid"
    assert received == []


@pytest.mark.parametrize(
    "origin",
    [
        "http://169.254.169.254",
        "http://fixture-secret@example.com",
        "file:///fixture-secret",
        "http://[",
    ],
)
def test_authorization_validates_destination_before_storing(origin):
    with pytest.raises(AeroError) as error:
        transport().authorization(origin, "Bearer fixture-secret")
    assert "fixture-secret" not in str(error.value)


def test_authorization_uses_canonical_origin_and_exact_scheme(
    monkeypatch, credential_site
):
    url, _ = credential_site
    monkeypatch.setattr(
        "socket.getaddrinfo",
        lambda *args: [(2, 1, 6, "", ("127.0.0.1", 80))],
    )
    with_transport = transport()
    configured = with_transport.authorization(
        "HTTP://EXAMPLE.COM.:80/", "Bearer fixture-secret"
    )
    assert configured["origin"] == "http://example.com"
    outgoing = []

    def capture(target, method, headers, *args):
        outgoing.append(headers)
        return Response(target.url, 200, {}, b"")

    monkeypatch.setattr(
        with_transport,
        "_exchange",
        capture,
    )
    with_transport._browser_request("http://example.com:80/page")
    assert outgoing[-1]["Authorization"] == "Bearer fixture-secret"
    with_transport._browser_request("https://example.com:80/page")
    assert "Authorization" not in outgoing[-1]
    with_transport._browser_request(url)
    assert "Authorization" not in outgoing[-1]
    with_transport.close()
