"""Host relay bound to the isolated Chromium tab's live top-level CDP context."""

import asyncio
import base64
import json
import re
import secrets
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from playwright.async_api import CDPSession as AsyncCDPSession
from playwright.async_api import Error as PlaywrightError
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException
from websockets.typing import Origin

from aerobrowse.errors import AeroError
from aerobrowse.security import Destination, SafeTransport

_BINDING = "__aeroSocketBinding"
_RUNTIME = Path(__file__).with_name("websocket_runtime.js").read_text(encoding="utf-8")
_MESSAGE = 256 * 1024
_TOTAL = 8 * 1024 * 1024


def _origin(url: str) -> tuple[str, str, int]:
    parts = urlsplit(url)
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
    ):
        raise ValueError("Unverified document origin")
    default = 443 if parts.scheme == "https" else 80
    return (
        parts.scheme,
        parts.hostname,
        parts.port if parts.port is not None else default,
    )


async def _dial(target: Destination) -> socket.socket:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 5
    for index, address in enumerate(target.addresses):
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise TimeoutError("WebSocket connect deadline exceeded")
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        sock = None
        try:
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.setblocking(False)
            await asyncio.wait_for(
                loop.sock_connect(sock, (address, target.port)),
                timeout=remaining / (len(target.addresses) - index),
            )
            return sock
        except BaseException as exc:
            if sock is not None:
                sock.close()
            if not isinstance(exc, OSError) or index + 1 == len(target.addresses):
                raise
    raise OSError("No validated address")


@dataclass
class _Channel:
    task: asyncio.Task[None]
    queue: asyncio.Queue[str | bytes] = field(
        default_factory=lambda: asyncio.Queue(maxsize=4)
    )
    sent: int = 0

    def receive(self, event: dict[str, Any]) -> None:
        data = event.get("data")
        if event.get("type") != "message" or not isinstance(data, str):
            self.task.cancel()
            return
        try:
            value: str | bytes = (
                base64.b64decode(data, validate=True) if event.get("binary") else data
            )
            size = len(value) if isinstance(value, bytes) else len(value.encode())
            self.sent += size
            if size > _MESSAGE or self.sent > _TOTAL:
                raise ValueError("Socket message limit")
            self.queue.put_nowait(value)
        except (ValueError, asyncio.QueueFull):
            self.task.cancel()


@dataclass
class _Document:
    session: AsyncCDPSession
    frame: str
    context: int
    unique: str
    origin: str
    channels: dict[str, _Channel] = field(default_factory=dict)
    live: bool = True

    def retire(self) -> None:
        self.live = False
        for channel in self.channels.values():
            channel.task.cancel()

    async def verify(self) -> None:
        # The frame tree supplies Chromium's security origin, not a claim by page JS.
        tree = await self.session.send("Page.getFrameTree")
        frame = tree["frameTree"]["frame"]
        if (
            not self.live
            or frame["id"] != self.frame
            or frame.get("parentId")
            or _origin(frame["securityOrigin"]) != _origin(self.origin)
            or _origin(frame["url"]) != _origin(self.origin)
        ):
            raise ValueError("Unverified document")

    async def dispatch(self, key: str, kind: str, **data: Any) -> None:
        if not self.live:
            return
        payload = json.dumps({"type": kind, "id": key, **data}, ensure_ascii=True)
        # Numeric context IDs may be reused across process swaps. Never evaluate
        # a reply in a replacement document or the session's implicit context.
        await self.session.send(
            "Runtime.evaluate",
            {
                "uniqueContextId": self.unique,
                "expression": f"globalThis.__aeroSocketDispatch({payload})",
            },
        )


class WebSocketBroker:
    def __init__(self, transport: SafeTransport):
        self.transport = transport
        self.tasks: set[asyncio.Task[None]] = set()

    def install(self, page: Any, session: Any) -> None:
        # WebSocketRoute has no trusted initiating frame. Use the browser's
        # binding event on this page's own CDP session, never page.frames URLs.
        top = session.send("Page.getFrameTree")["frameTree"]["frame"]["id"]
        token = secrets.token_hex(32)
        async_session = AsyncCDPSession(session._impl_obj)
        current: _Document | None = None

        def clear(*_: Any) -> None:
            nonlocal current
            if current is not None:
                current.retire()
                current = None

        def created(event: dict[str, Any]) -> None:
            nonlocal current
            context = event["context"]
            aux = context.get("auxData", {})
            if aux.get("isDefault") is not True or aux.get("frameId") != top:
                return
            clear()
            if context.get("uniqueId") and isinstance(context.get("origin"), str):
                current = _Document(
                    async_session,
                    top,
                    context["id"],
                    context["uniqueId"],
                    context["origin"],
                )

        def destroyed(event: dict[str, Any]) -> None:
            if (
                current is not None
                and event.get("executionContextId") == current.context
            ):
                clear()

        def bound(event: dict[str, Any]) -> None:
            doc = current
            if (
                doc is None
                or event.get("name") != _BINDING
                or event.get("executionContextId") != doc.context
            ):
                return
            raw = event.get("payload")
            if not isinstance(raw, str) or len(raw) > 2 * _MESSAGE + 16384:
                return
            try:
                message = json.loads(raw)
            except (ValueError, RecursionError):
                return
            if not isinstance(message, dict) or message.get("token") != token:
                return
            key = message.get("id")
            if not isinstance(key, str) or not 1 <= len(key) <= 32:
                return
            if message.get("type") != "connect":
                if key in doc.channels:
                    doc.channels[key].receive(message)
                return
            if key in doc.channels:
                return
            task = asyncio.create_task(
                self._serve(doc, key, message, len(self.tasks) < 8)
            )
            self.tasks.add(task)
            doc.channels[key] = _Channel(task)

            def finished(done: asyncio.Task[None]) -> None:
                self.tasks.discard(done)
                doc.channels.pop(key, None)

            task.add_done_callback(finished)

        session.on("Runtime.executionContextCreated", created)
        session.on("Runtime.executionContextDestroyed", destroyed)
        session.on("Runtime.executionContextsCleared", clear)
        session.on("Runtime.bindingCalled", bound)
        page.on("close", clear)
        page.on("crash", clear)
        session.send("Page.enable")
        session.send("Runtime.enable")
        session.send("Runtime.addBinding", {"name": _BINDING})
        source = _RUNTIME.replace("__AERO_SOCKET_TOKEN__", token)
        session.send(
            "Page.addScriptToEvaluateOnNewDocument",
            {
                "source": "if (window === window.top) {" + source + "\n}",
            },
        )

    async def _serve(
        self, doc: _Document, key: str, request: dict[str, Any], admitted: bool
    ) -> None:
        raw_socket = None
        try:
            if not admitted or not doc.live:
                return
            raw, protocols = request.get("url"), request.get("protocols")
            if (
                not isinstance(raw, str)
                or not isinstance(protocols, list)
                or len(protocols) > 1
            ):
                return
            if any(
                not isinstance(p, str)
                or not re.fullmatch(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]{1,128}", p)
                for p in protocols
            ):
                return
            parts = urlsplit(raw)
            if parts.scheme not in {"ws", "wss"} or parts.fragment:
                return
            scheme = "https" if parts.scheme == "wss" else "http"
            url = urlunsplit((scheme, parts.netloc, parts.path, parts.query, ""))
            if _origin(url) != _origin(doc.origin):
                return
            await doc.verify()
            target = await asyncio.to_thread(self.transport.policy.validate, url)
            if not doc.live:
                return
            raw_socket = await _dial(target)
            await doc.verify()
            cookies = await doc.session.send(
                "Network.getCookies", {"urls": [target.url]}
            )
            if not doc.live:
                return
            headers = {
                "Cookie": "; ".join(
                    cookie["name"] + "=" + cookie["value"]
                    for cookie in cookies["cookies"]
                    if "partitionKey" not in cookie
                )
            }
            with self.transport._authorization_lock:
                configured = self.transport._authorization
            if configured is not None and configured[0] == (
                target.scheme,
                target.host,
                target.port,
            ):
                headers["Authorization"] = configured[1]
            options: dict[str, Any] = (
                {"ssl": self.transport._https_context(), "server_hostname": target.host}
                if parts.scheme == "wss"
                else {}
            )
            async with connect(
                raw,
                sock=raw_socket,
                proxy=None,
                additional_headers=headers,
                origin=Origin(doc.origin),
                subprotocols=protocols or None,
                compression=None,
                open_timeout=5,
                close_timeout=1,
                max_size=_MESSAGE,
                max_queue=4,
                **options,
            ) as upstream:
                raw_socket = None
                if upstream.subprotocol != (protocols[0] if protocols else None):
                    return
                await doc.dispatch(key, "open", protocol=upstream.subprotocol or "")

                async def send() -> None:
                    while True:
                        await upstream.send(await doc.channels[key].queue.get())

                received = 0
                writer = asyncio.create_task(send())
                try:
                    async with asyncio.timeout(300):
                        async for value in upstream:
                            binary = isinstance(value, bytes)
                            received += (
                                len(value)
                                if isinstance(value, bytes)
                                else len(value.encode())
                            )
                            if received > _TOTAL:
                                break
                            data = (
                                base64.b64encode(value).decode()
                                if isinstance(value, bytes)
                                else value
                            )
                            await doc.dispatch(key, "message", binary=binary, data=data)
                finally:
                    writer.cancel()
                    await asyncio.gather(writer, return_exceptions=True)
        except (
            AeroError,
            OSError,
            KeyError,
            ValueError,
            WebSocketException,
            PlaywrightError,
        ):
            pass
        finally:
            if raw_socket is not None:
                raw_socket.close()
            try:
                await doc.dispatch(key, "closed")
            except PlaywrightError:
                pass  # The document closed while dispatch was in flight.

    def close(self) -> None:
        for task in tuple(self.tasks):
            task.cancel()
