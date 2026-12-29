"""URL policy and DNS-pinned transport; no implicit redirects or environment proxies."""

import http.client
import ipaddress
import re
import select
import socket
import ssl
import threading
import time
import zlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import SplitResult, urljoin, urlsplit, urlunsplit

import idna

from aerobrowse.errors import AeroError

DEADLINE_MESSAGE = "Request deadline exceeded"

if TYPE_CHECKING:
    from concurrent.futures import ThreadPoolExecutor

_dns_slots = threading.BoundedSemaphore(4)
_dns_lock = threading.Lock()
_dns_workers: "ThreadPoolExecutor | None" = None
_tls_lock = threading.Lock()
_tls_context: ssl.SSLContext | None = None


def _resolver() -> "ThreadPoolExecutor":
    global _dns_workers
    with _dns_lock:
        if _dns_workers is None:
            from concurrent.futures import ThreadPoolExecutor

            _dns_workers = ThreadPoolExecutor(
                max_workers=4, thread_name_prefix="aero-dns"
            )
        return _dns_workers


def _default_tls_context() -> ssl.SSLContext:
    global _tls_context
    with _tls_lock:
        if _tls_context is None:
            _tls_context = ssl.create_default_context()
        return _tls_context


@dataclass(frozen=True)
class Limits:
    url_chars: int = 8192
    response_bytes: int = 4 * 1024 * 1024
    body_bytes: int = 4 * 1024 * 1024
    timeout: float = 20.0
    redirects: int = 5
    html_nodes: int = 100_000
    html_depth: int = 128
    browser_body_bytes: int = 17 * 1024 * 1024
    browser_response_bytes: int = 16 * 1024 * 1024

    def __post_init__(self) -> None:
        if not (0 < self.timeout <= 120 and 0 <= self.redirects <= 10):
            raise ValueError("Invalid timeout or redirect limit")
        if any(
            v <= 0
            for v in (
                self.url_chars,
                self.response_bytes,
                self.body_bytes,
                self.browser_body_bytes,
                self.browser_response_bytes,
                self.html_nodes,
                self.html_depth,
            )
        ):
            raise ValueError("Limits must be positive")


@dataclass(frozen=True)
class Destination:
    url: str
    host: str
    port: int
    scheme: str
    addresses: tuple[str, ...]

    @property
    def pool_key(self) -> tuple[str, str, int, tuple[str, ...]]:
        # DNS order guides new dials, but only the validated pins identify a pool.
        return self.scheme, self.host, self.port, tuple(sorted(self.addresses))


class NetworkPolicy:
    def __init__(
        self, *, allow_networks: tuple[str, ...] = (), limits: Limits | None = None
    ):
        self.limits = limits or Limits()
        self.allow_networks = tuple(
            ipaddress.ip_network(n, strict=True) for n in allow_networks
        )

    def check_address(self, value: str) -> str:
        try:
            address = ipaddress.ip_address(value)
        except ValueError as exc:
            raise AeroError("INVALID_URL", "Invalid IP address") from exc
        special = isinstance(address, ipaddress.IPv6Address) and (
            address.ipv4_mapped is not None
            or address.sixtofour is not None
            or address.teredo is not None
            or address in ipaddress.ip_network("64:ff9b::/96")
        )
        if isinstance(address, ipaddress.IPv4Address):
            special = (
                special
                or address in ipaddress.ip_network("192.88.99.0/24")
                or address in ipaddress.ip_network("192.0.0.0/24")
            )
        else:
            special = (
                special
                or address in ipaddress.ip_network("2001::/23")
                or address in ipaddress.ip_network("2001:db8::/32")
                or address in ipaddress.ip_network("3fff::/20")
            )
        allowed = any(
            address in n for n in self.allow_networks if n.version == address.version
        )
        if (
            special
            or address.is_link_local
            or (not address.is_global or address.is_multicast or address.is_reserved)
            and not allowed
        ):
            raise AeroError(
                "BLOCKED_DESTINATION", "Destination is not permitted by network policy"
            )
        return str(address)

    def validate(self, url: str, timeout: float | None = None) -> Destination:
        self._check_url_text(url)
        try:
            parts, host, port = self._parse_authority(url)
            host, addresses = self._destination_addresses(
                host, port, timeout or self.limits.timeout
            )
            # Validate the complete answer before connecting. Keep DNS order
            # within each family, trying IPv4 first.
            pins = dict.fromkeys(self.check_address(a) for a in addresses)
            checked = tuple(sorted(pins, key=lambda ip: ":" in ip))
            if not checked:
                raise AeroError("DNS_ERROR", "DNS returned no usable addresses")
            authority = f"[{host}]" if ":" in host else host
            normalized = urlunsplit(
                (
                    parts.scheme,
                    f"{authority}:{port}",
                    parts.path or "/",
                    parts.query,
                    "",
                )
            )
            return Destination(normalized, host, port, parts.scheme, checked)
        except ValueError as exc:
            raise AeroError("INVALID_URL", "URL is malformed or unsupported") from exc

    def _check_url_text(self, url: str) -> None:
        if not isinstance(url, str) or not url or len(url) > self.limits.url_chars:
            raise AeroError("INVALID_URL", "URL is empty or exceeds the length limit")
        if re.search(r"[\x00-\x20\x7f\\]", url):
            raise AeroError("INVALID_URL", "URL contains prohibited characters")

    @staticmethod
    def _parse_authority(url: str) -> tuple[SplitResult, str, int]:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("scheme")
        if parts.username is not None or "%" in parts.hostname:
            raise ValueError("credentials or zone")
        host = parts.hostname.rstrip(".").lower()
        port = parts.port or (443 if parts.scheme == "https" else 80)
        if not 1 <= port <= 65535:
            raise ValueError("port")
        return parts, host, port

    def _destination_addresses(
        self, host: str, port: int, timeout: float
    ) -> tuple[str, tuple[str, ...]]:
        try:
            literal = ipaddress.ip_address(host)
        except ValueError:
            normalized = self._normalize_hostname(host)
            return normalized, self._resolve(normalized, port, timeout)
        return str(literal), (str(literal),)

    @staticmethod
    def _normalize_hostname(host: str) -> str:
        host = idna.encode(host, uts46=True, std3_rules=True).decode("ascii")
        if "." not in host or host.endswith(
            (".localhost", ".local", ".internal", ".home", ".lan")
        ):
            raise AeroError(
                "BLOCKED_DESTINATION", "Internal hostnames are not permitted"
            )
        if re.fullmatch(r"[0-9.]+", host) or any(
            part.startswith("0x") for part in host.split(".")
        ):
            raise ValueError("alternate IP notation")
        return host

    @staticmethod
    def _resolve(host: str, port: int, timeout: float) -> tuple[str, ...]:
        workers = _resolver()
        deadline = time.monotonic() + timeout
        slots = _dns_slots
        if not slots.acquire(timeout=timeout):
            raise AeroError("DNS_BUSY", "DNS capacity exhausted")
        try:
            future = workers.submit(
                socket.getaddrinfo, host, port, 0, socket.SOCK_STREAM
            )
        except BaseException:
            slots.release()
            raise
        # A timed out lookup still occupies a worker until getaddrinfo returns.
        future.add_done_callback(lambda _: slots.release())
        try:
            answers = future.result(timeout=max(0, deadline - time.monotonic()))
            return tuple(str(item[4][0]) for item in answers)
        except TimeoutError as exc:
            raise AeroError("TIMEOUT", "DNS resolution timed out") from exc
        except OSError as exc:
            raise AeroError("DNS_ERROR", "DNS resolution failed") from exc


class _PinnedConnection(http.client.HTTPConnection):
    timeout: float

    def __init__(
        self,
        target: Destination,
        timeout: float,
        tls_context: ssl.SSLContext | None = None,
    ):
        super().__init__(target.host, target.port, timeout=timeout)
        self.target = target
        self.tls_context = tls_context
        self.active_socket: socket.socket | None = None
        self.expired = False

    def abort(self) -> None:
        self.expired = True
        sock = self.active_socket
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                # Socket already closed by normal completion/connection failure.
                return

    def _dial(self, deadline: float) -> socket.socket:
        pins = self.target.addresses
        for index, address in enumerate(pins):
            remaining = deadline - time.monotonic()
            if self.expired or remaining <= 0:
                raise TimeoutError(DEADLINE_MESSAGE)
            family = socket.AF_INET6 if ":" in address else socket.AF_INET
            sock = None
            try:
                sock = socket.socket(family, socket.SOCK_STREAM)
                self.active_socket = sock
                sock.settimeout(remaining / (len(pins) - index))
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.connect((address, self.target.port))
                return sock
            except BaseException as exc:
                if sock is not None:
                    sock.close()
                self.active_socket = None
                if (
                    not isinstance(exc, OSError)
                    or self.expired
                    or index + 1 == len(pins)
                ):
                    raise
        raise OSError("No validated address")

    def connect(self) -> None:
        # TLS and request transmission happen only once, outside the dial loop.
        deadline = time.monotonic() + self.timeout
        sock = self._dial(deadline)
        try:
            remaining = deadline - time.monotonic()
            if self.expired or remaining <= 0:
                raise TimeoutError(DEADLINE_MESSAGE)
            sock.settimeout(remaining)
            if self.target.scheme == "https":
                context = self.tls_context or _default_tls_context()
                sock = context.wrap_socket(
                    sock,
                    server_hostname=self.target.host,
                    do_handshake_on_connect=False,
                )
                self.active_socket = sock
                sock.do_handshake()
            self.sock = sock
            self.active_socket = sock
        except BaseException:
            sock.close()
            raise


@dataclass(frozen=True)
class Response:
    url: str
    status: int
    headers: dict[str, str]
    body: bytes
    # Populated only by the private Chromium broker path. Never log cookie values.
    set_cookies: tuple[str, ...] = field(default=(), repr=False)


class SafeTransport:
    def __init__(
        self, policy: NetworkPolicy | None = None, *, keep_alive: bool = False
    ):
        self.policy = policy or NetworkPolicy()
        self._tls_context: ssl.SSLContext | None = None
        self._connections: dict[
            tuple[str, str, int, tuple[str, ...]], list[_PinnedConnection]
        ] = {}
        self._connections_lock = threading.Lock()
        self._closed = False
        self._keep_alive = keep_alive
        self._authorization: tuple[tuple[str, str, int], str] | None = None
        self._authorization_lock = threading.Lock()

    def authorization(self, origin: str, value: str | None = None) -> dict[str, object]:
        """Configure one exact origin in this browser broker without exposing its value."""
        self.policy._check_url_text(origin)
        try:
            parts = urlsplit(origin)
        except ValueError as exc:
            raise AeroError(
                "INVALID_ARGUMENT", "Authorization requires an HTTP origin"
            ) from exc
        if parts.path not in {"", "/"} or "?" in origin or "#" in origin:
            raise AeroError("INVALID_ARGUMENT", "Authorization requires an HTTP origin")
        if value is not None and (
            not isinstance(value, str)
            or not 1 <= len(value) <= 8192
            or any(ord(char) < 32 or ord(char) > 126 for char in value)
        ):
            raise AeroError("INVALID_ARGUMENT", "Authorization value is invalid")
        target = self.policy.validate(origin)
        key = (target.scheme, target.host, target.port)
        authority = f"[{target.host}]" if ":" in target.host else target.host
        if target.port != (443 if target.scheme == "https" else 80):
            authority += f":{target.port}"
        canonical_origin = f"{target.scheme}://{authority}"
        with self._authorization_lock:
            if value is not None:
                self._authorization = (key, value)
            elif self._authorization is not None and self._authorization[0] == key:
                self._authorization = None
        return {
            "success": True,
            "origin": canonical_origin,
            "configured": value is not None,
        }

    def close(self) -> None:
        with self._authorization_lock:
            self._authorization = None
        with self._connections_lock:
            self._closed = True
            connections = [
                conn for group in self._connections.values() for conn in group
            ]
            self._connections.clear()
        for connection in connections:
            connection.close()

    def _connection(self, target: Destination, timeout: float) -> _PinnedConnection:
        key = target.pool_key
        with self._connections_lock:
            group = self._connections.get(key)
            connection = group.pop() if group else None
            if group == []:
                self._connections.pop(key, None)
        if connection is None:
            context = self._https_context() if target.scheme == "https" else None
            return _PinnedConnection(target, timeout, context)
        if connection.sock is None or select.select([connection.sock], [], [], 0)[0]:
            connection.close()
            context = self._https_context() if target.scheme == "https" else None
            return _PinnedConnection(target, timeout, context)
        connection.timeout = timeout
        if connection.sock:
            connection.sock.settimeout(timeout)
        return connection

    def _release_connection(
        self, target: Destination, connection: _PinnedConnection
    ) -> None:
        key = target.pool_key
        with self._connections_lock:
            count = sum(len(group) for group in self._connections.values())
            if not self._closed and not connection.expired and count < 16:
                self._connections.setdefault(key, []).append(connection)
                return
        connection.close()

    def _https_context(self) -> ssl.SSLContext:
        return self._tls_context or _default_tls_context()

    def request(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        body: bytes = b"",
        follow_redirects: bool = True,
    ) -> Response:
        return self._request(url, method, headers, body, follow_redirects, False)

    def _browser_request(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        body: bytes = b"",
    ) -> Response:
        """One pinned hop using Chromium-owned cookies, never a transport cookie jar.

        Call only with intercepted Chromium request headers. Chromium chooses cookies
        for each redirect and processes Set-Cookie using its own scope/SameSite rules.
        Only explicitly configured origin-scoped Authorization is injected by the broker.
        """
        return self._request(url, method, headers, body, False, True)

    def _request(
        self,
        url: str,
        method: str,
        headers: dict[str, str] | None,
        body: bytes,
        follow_redirects: bool,
        browser_credentials: bool,
    ) -> Response:
        self._check_request(method, body, browser_credentials)
        safe_headers = self._safe_request_headers(headers, browser_credentials)
        deadline = time.monotonic() + self.policy.limits.timeout
        try:
            return self._follow_request(
                url,
                method,
                safe_headers,
                body,
                deadline,
                follow_redirects,
                browser_credentials,
            )
        except TimeoutError as exc:
            raise AeroError("TIMEOUT", "Network operation timed out") from exc
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise AeroError("NETWORK_ERROR", "Network request failed") from exc

    def _check_request(
        self, method: str, body: bytes, browser_credentials: bool = False
    ) -> None:
        limit = (
            self.policy.limits.browser_body_bytes
            if browser_credentials
            else self.policy.limits.body_bytes
        )
        if len(body) > limit:
            raise AeroError("REQUEST_TOO_LARGE", "Request body exceeds limit")
        if method not in {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}:
            raise AeroError("INVALID_REQUEST", "Unsupported HTTP method")

    @staticmethod
    def _safe_request_headers(
        headers: dict[str, str] | None, browser_credentials: bool = False
    ) -> dict[str, str]:
        safe = {
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.5",
            "Accept-Encoding": "gzip, deflate",
            "User-Agent": "AeroBrowse/0.2.0 (https://github.com/k39139215-gif/aerobrowse)",
        }
        permitted = {"accept", "accept-language", "content-type", "user-agent"}
        if browser_credentials:
            permitted |= {
                "range",
                "if-range",
                "cookie",
                "origin",
                "referer",
                "sec-fetch-site",
                "sec-fetch-mode",
                "sec-fetch-dest",
                "sec-fetch-user",
            }
        for key, value in (headers or {}).items():
            if key.lower() not in permitted:
                continue
            if len(value) > 8192 or "\r" in value or "\n" in value:
                raise AeroError("INVALID_REQUEST", "Invalid request header")
            safe[key] = value
        return safe

    @staticmethod
    def _remaining(deadline: float) -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AeroError("TIMEOUT", DEADLINE_MESSAGE)
        return remaining

    def _follow_request(
        self,
        url: str,
        method: str,
        headers: dict[str, str],
        body: bytes,
        deadline: float,
        follow_redirects: bool,
        browser_credentials: bool = False,
    ) -> Response:
        for hop in range(self.policy.limits.redirects + 1):
            target = self.policy.validate(url, self._remaining(deadline))
            outgoing_headers = dict(headers)
            if browser_credentials:
                with self._authorization_lock:
                    configured = self._authorization
                if configured is not None and configured[0] == (
                    target.scheme,
                    target.host,
                    target.port,
                ):
                    outgoing_headers["Authorization"] = configured[1]
            result = self._exchange(
                target,
                method,
                outgoing_headers,
                body,
                deadline,
                hop,
                browser_credentials,
            )
            if result.status not in {301, 302, 303, 307, 308} or not follow_redirects:
                return result
            url = result.headers["location"]
            if result.status == 303 or result.status in {301, 302} and method == "POST":
                method, body = "GET", b""
        raise AeroError("NETWORK_ERROR", "Request did not complete")

    def _exchange(
        self,
        target: Destination,
        method: str,
        headers: dict[str, str],
        body: bytes,
        deadline: float,
        hop: int,
        browser_credentials: bool = False,
    ) -> Response:
        # Every checkout follows current DNS validation. Connections never cross
        # a destination's authority, scheme, or validated address set.
        conn = self._connection(target, self._remaining(deadline))
        reusable = False
        watchdog = threading.Timer(max(0.001, deadline - time.monotonic()), conn.abort)
        watchdog.daemon = True
        watchdog.start()
        try:
            parts = urlsplit(target.url)
            conn.request(
                method,
                urlunsplit(("", "", parts.path, parts.query, "")),
                body=body,
                headers=headers,
            )
            response = conn.getresponse()
            if conn.expired:
                raise AeroError("TIMEOUT", DEADLINE_MESSAGE)
            result = self._response(
                target, response, conn, deadline, hop, browser_credentials
            )
            reusable = (
                (browser_credentials or self._keep_alive)
                and response.isclosed()
                and not response.will_close
                and not conn.expired
            )
            return result
        except (OSError, http.client.HTTPException) as exc:
            if conn.expired or time.monotonic() >= deadline:
                raise AeroError("TIMEOUT", DEADLINE_MESSAGE) from exc
            raise
        finally:
            watchdog.cancel()
            watchdog.join()
            if reusable:
                self._release_connection(target, conn)
            else:
                conn.close()

    def _response(
        self,
        target: Destination,
        response: http.client.HTTPResponse,
        conn: _PinnedConnection,
        deadline: float,
        hop: int,
        browser_credentials: bool = False,
    ) -> Response:
        headers = {
            key.lower(): value
            for key, value in response.getheaders()
            if key.lower() not in {"set-cookie", "authorization", "proxy-authorization"}
        }
        set_cookies = (
            tuple(response.headers.get_all("Set-Cookie", []))
            if browser_credentials
            else ()
        )
        if sum(len(value) for value in set_cookies) > 16384 or any(
            "\r" in value or "\n" in value or "\x00" in value for value in set_cookies
        ):
            raise AeroError("INVALID_RESPONSE", "Invalid cookie response headers")
        if response.status in {301, 302, 303, 307, 308}:
            return self._redirect_response(
                target, response, headers, deadline, hop, set_cookies
            )
        body = self._read_body(response, conn, deadline, browser_credentials)
        return Response(target.url, response.status, headers, body, set_cookies)

    def _redirect_response(
        self,
        target: Destination,
        response: http.client.HTTPResponse,
        headers: dict[str, str],
        deadline: float,
        hop: int,
        set_cookies: tuple[str, ...] = (),
    ) -> Response:
        location = response.getheader("Location")
        if not location:
            raise AeroError("INVALID_REDIRECT", "Redirect has no destination")
        if hop == self.policy.limits.redirects:
            raise AeroError("TOO_MANY_REDIRECTS", "Redirect limit exceeded")
        validated = self.policy.validate(
            urljoin(target.url, location), max(0.001, deadline - time.monotonic())
        )
        headers["location"] = validated.url
        return Response(target.url, response.status, headers, b"", set_cookies)

    def _read_body(
        self,
        response: http.client.HTTPResponse,
        conn: _PinnedConnection,
        deadline: float,
        browser_credentials: bool = False,
    ) -> bytes:
        if getattr(response, "_method", None) == "HEAD":
            return b""
        content_encoding = response.getheader("Content-Encoding", "identity").lower()
        if content_encoding not in {"identity", "", "gzip", "deflate"}:
            raise AeroError(
                "UNSUPPORTED_ENCODING", "Response compression is unsupported"
            )
        limit = (
            self.policy.limits.browser_response_bytes
            if browser_credentials
            else self.policy.limits.response_bytes
        )
        length = response.getheader("Content-Length")
        if length and int(length) > limit:
            raise AeroError("RESPONSE_TOO_LARGE", "Response exceeds limit")
        chunks = bytearray()
        decoder = (
            zlib.decompressobj(
                16 + zlib.MAX_WBITS if content_encoding == "gzip" else zlib.MAX_WBITS
            )
            if content_encoding in {"gzip", "deflate"}
            else None
        )
        received = 0
        while True:
            remaining = self._remaining(deadline)
            if conn.sock:
                conn.sock.settimeout(remaining)
            chunk = response.read1(min(65536, limit + 1 - received))
            if not chunk:
                if decoder is not None and not decoder.eof:
                    raise AeroError(
                        "INVALID_RESPONSE", "Compressed response is incomplete"
                    )
                return bytes(chunks)
            received += len(chunk)
            if received > limit:
                raise AeroError("RESPONSE_TOO_LARGE", "Response exceeds limit")
            if decoder is not None:
                try:
                    chunk = decoder.decompress(chunk, limit + 1 - len(chunks))
                except zlib.error as exc:
                    raise AeroError(
                        "INVALID_RESPONSE", "Compressed response is malformed"
                    ) from exc
                if decoder.unused_data:
                    raise AeroError(
                        "INVALID_RESPONSE", "Compressed response has trailing data"
                    )
            chunks.extend(chunk)
            if len(chunks) > limit:
                raise AeroError("RESPONSE_TOO_LARGE", "Response exceeds limit")
