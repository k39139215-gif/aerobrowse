"""Bounded WebSocket relay through sockets pinned by the browser network policy."""

import asyncio
import socket
from typing import Any, cast
from urllib.parse import urlsplit, urlunsplit

from playwright.async_api import BrowserContext as AsyncBrowserContext
from playwright.async_api import WebSocketRoute as AsyncWebSocketRoute
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException
from websockets.typing import Origin

from aerobrowse.errors import AeroError
from aerobrowse.security import Destination


def _site(url: str) -> tuple[str, str, int] | None:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    port = (
        parts.port
        if parts.port is not None
        else (443 if parts.scheme == "https" else 80)
    )
    return parts.scheme, parts.hostname, port


async def _dial(target: Destination) -> socket.socket:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 5
    for index, address in enumerate(target.addresses):
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise TimeoutError
        sock = None
        try:
            sock = socket.socket(
                socket.AF_INET6 if ":" in address else socket.AF_INET,
                socket.SOCK_STREAM,
            )
            sock.setblocking(False)
            await asyncio.wait_for(
                loop.sock_connect(sock, (address, target.port)),
                timeout=remaining / (len(target.addresses) - index),
            )
            return sock
        except OSError:
            if sock is not None:
                sock.close()
            if index + 1 == len(target.addresses):
                raise
        except BaseException:
            if sock is not None:
                sock.close()
            raise
    raise OSError("No validated addresses")


class WebSocketBroker:
    def __init__(self, transport):
        self.transport = transport
        self.tasks = set()

    async def route(self, route, page):
        ws = AsyncWebSocketRoute(route._impl_obj)
        if len(self.tasks) >= 8:
            await ws._impl_obj._after_handle()
            await ws.close(code=1008, reason="Connection limit")
            return
        task = cast(asyncio.Task[Any], asyncio.current_task())
        self.tasks.add(task)
        raw_socket = None

        def cancel(*args):
            task.cancel()

        page.on("close", cancel)
        page.on("framenavigated", cancel)
        page.on("frameattached", cancel)
        try:
            parts = urlsplit(route.url)
            origin = urlsplit(page.url)
            target_port = parts.port or (443 if parts.scheme == "wss" else 80)
            page_port = origin.port or (443 if origin.scheme == "https" else 80)
            if len(route.protocols) > 1:
                raise AeroError(
                    "INVALID_URL",
                    "Only WebSockets with at most one subprotocol are supported",
                )
            if (
                parts.scheme not in {"ws", "wss"}
                or parts.fragment
                or not parts.hostname
                or (
                    parts.hostname,
                    target_port,
                    parts.scheme == "wss",
                )
                != (
                    origin.hostname,
                    page_port,
                    origin.scheme == "https",
                )
            ):
                raise AeroError("INVALID_URL", "Invalid WebSocket URL")
            # Playwright's socket route does not identify its initiating frame.
            # Never lend page credentials to a foreign or opaque frame.
            site = _site(page.url)
            if (
                site is None
                or not page.frames
                or any(_site(frame.url) != site for frame in page.frames)
            ):
                raise AeroError("BLOCKED_DESTINATION", "Unverified WebSocket frame")
            http_scheme = "https" if parts.scheme == "wss" else "http"
            target = await asyncio.to_thread(
                self.transport.policy.validate,
                urlunsplit((http_scheme, parts.netloc, parts.path, parts.query, "")),
            )
            raw_socket = await _dial(target)
            context = AsyncBrowserContext(page.context._impl_obj)
            cookies = await context.cookies(target.url)
            headers = {
                "Cookie": "; ".join(
                    cookie["name"] + "=" + cookie["value"] for cookie in cookies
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
            options = (
                {"ssl": self.transport._https_context(), "server_hostname": target.host}
                if parts.scheme == "wss"
                else {}
            )
            # Iterating redirect responses would require validating and pinning every new hop.
            async with connect(
                route.url,
                sock=raw_socket,
                proxy=None,
                additional_headers=headers,
                origin=Origin(f"{origin.scheme}://{origin.netloc}"),
                subprotocols=route.protocols or None,
                compression=None,
                open_timeout=5,
                close_timeout=1,
                max_size=256 * 1024,
                max_queue=4,
                **options,
            ) as upstream:
                raw_socket = None
                if upstream.subprotocol != (
                    route.protocols[0] if route.protocols else None
                ):
                    raise AeroError(
                        "UNSUPPORTED_CAPABILITY",
                        "Server declined the requested subprotocol",
                    )
                sent = 0
                received = 0

                queue: asyncio.Queue[str | bytes] = asyncio.Queue(maxsize=4)

                def message(value):
                    nonlocal sent
                    length = (
                        len(value.encode("utf-8"))
                        if isinstance(value, str)
                        else len(value)
                    )
                    sent += length
                    if length > 256 * 1024 or sent > 8 * 1024 * 1024 or queue.full():
                        task.cancel()
                        return
                    queue.put_nowait(value)

                async def write_messages():
                    while True:
                        await upstream.send(await queue.get())

                def closed(code, reason):
                    task.cancel()

                ws.on_message(message)
                ws.on_close(closed)
                writer = asyncio.create_task(write_messages())
                await ws._impl_obj._after_handle()
                try:
                    async with asyncio.timeout(300):
                        async for value in upstream:
                            received += (
                                len(value.encode("utf-8"))
                                if isinstance(value, str)
                                else len(value)
                            )
                            if received > 8 * 1024 * 1024:
                                await upstream.close(code=1009, reason="Message limit")
                                break
                            ws.send(value)
                finally:
                    writer.cancel()
                    await asyncio.gather(writer, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except (AeroError, OSError, ValueError, WebSocketException, TimeoutError):
            pass
        finally:
            if raw_socket is not None:
                raw_socket.close()
            self.tasks.discard(task)
            page.remove_listener("close", cancel)
            page.remove_listener("framenavigated", cancel)
            page.remove_listener("frameattached", cancel)
            await ws.close(code=1001, reason="Connection closed")

    def close(self):
        for task in tuple(self.tasks):
            task.cancel()
