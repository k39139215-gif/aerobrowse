"""Chromium lifecycle with mandatory OS network isolation and host HTTP broker."""

import asyncio
import base64
import json
import logging
import re
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from aerobrowse.actions import ActionContext
from aerobrowse.cdp_broker import install as install_broker
from aerobrowse.diagnostics import PageDiagnostics, validate_limit
from aerobrowse.errors import AeroError
from aerobrowse.isolation import IsolatedLauncher
from aerobrowse.portable import LIMIT, RUNTIME, state_cookies, upload_value
from aerobrowse.pruner import SemanticPruner
from aerobrowse.security import NetworkPolicy, SafeTransport
from aerobrowse.tokens import measure_output

if TYPE_CHECKING:
    from aerobrowse.websocket_broker import WebSocketBroker

log = logging.getLogger(__name__)
_PAINT = files("aerobrowse").joinpath("screenshot_ready.js").read_text("utf-8")


def _paint_script(full_page: bool) -> str:
    return _PAINT + (
        "\nwaitForScreenshot()" if full_page else "\nwaitForScreenshot(true)"
    )


class _Clip(TypedDict):
    x: float
    y: float
    width: float
    height: float


async def _fast_png(client: Any, clip: _Clip | None, limit: int) -> bytes | None:
    params: dict[str, Any] = {
        "format": "png",
        "optimizeForSpeed": True,
        "captureBeyondViewport": clip is not None,
    }
    if clip is not None:
        params["clip"] = {**clip, "scale": 1}
    try:
        result = await asyncio.wait_for(
            client.send("Page.captureScreenshot", params), 5
        )
    except PlaywrightError as exc:
        if "optimizeForSpeed" in str(exc) or "Invalid parameters" in str(exc):
            return None
        raise
    except TimeoutError:
        raise AeroError("SCREENSHOT_FAILED", "Chromium capture timed out") from None
    encoded = result["data"]
    if len(encoded) > ((limit + 2) // 3) * 4:
        return None
    data = base64.b64decode(encoded, validate=True)
    return data if len(data) <= limit else None


def _capture_clip(size: dict[str, Any]) -> _Clip:
    # Freeze the clip before painting so a growing page cannot enlarge it.
    width, height = size["width"], size["height"]
    if not (0 < width <= 16384 and 0 < height <= 16384 and width * height <= 16777216):
        raise AeroError("RESPONSE_TOO_LARGE", "Screenshot exceeds pixel limit")
    return {"x": 0, "y": 0, "width": width, "height": height}


def _batch_executable(chromium: str) -> str:
    """Prefer Playwright's matching Linux headless shell within the task budget."""
    path = Path(chromium)
    if path.parent.name != "chrome-linux64" or path.name != "chrome":
        return chromium
    build = path.parent.parent
    if not re.fullmatch(r"chromium-[0-9]+", build.name):
        return chromium
    shell = build.with_name(build.name.replace("chromium-", "chromium_headless_shell-"))
    binary = shell / "chrome-headless-shell-linux64" / "chrome-headless-shell"
    if binary.is_file() and binary.resolve().is_relative_to(
        build.parent.resolve() / shell.name
    ):
        return str(binary)
    return chromium


def _redirect_count(request: Any, limit: int) -> int:
    """Count adapter or Playwright redirects with bounded traversal."""
    count = getattr(request, "redirect_count", None)
    if isinstance(count, int) and not isinstance(count, bool):
        return count

    count = 0
    seen = {id(request)}
    previous = getattr(request, "redirected_from", None)
    while previous is not None and id(previous) not in seen:
        seen.add(id(previous))
        count += 1
        if count > limit:
            break
        previous = getattr(previous, "redirected_from", None)
    return count


class FidelityEngine:
    _websockets: "WebSocketBroker"

    def __init__(
        self,
        headless: bool = True,
        block_heavy_resources: bool = False,
        *,
        policy: NetworkPolicy | None = None,
    ):
        self.policy = policy or NetworkPolicy()
        self.transport = SafeTransport(self.policy)
        self.headless, self.block_heavy = headless, block_heavy_resources
        self.playwright: Any = None
        self.browser: Any = None
        self.current_context: Any = None
        self.current_page: Any = None
        self.launcher = IsolatedLauncher()
        self.pruner = SemanticPruner()
        self.generation = ""
        self._network_errors: dict[Any, AeroError] = {}
        self._action_context: ActionContext | None = None
        self._tabs: dict[str, Any] = {}
        self._brokers: dict[Any, Any] = {}
        self._diagnostics: dict[Any, PageDiagnostics] = {}
        self._creating_page = False
        self._pending_pages: list[Any] = []
        self.max_tabs = 8
        self._broker_slots: asyncio.Semaphore | None = None
        self._broker_executor: ThreadPoolExecutor | None = None
        self._owns_executor = False
        self._broker_pending: set[asyncio.Future[Any]] = set()
        self._captures: dict[asyncio.Task[bytes], tuple[int, FidelityEngine]] = {}

    def start_browser(self, *, screenshot_batch: bool = False) -> None:
        if self.browser and not self.browser.is_connected():
            self.close()
            raise AeroError(
                "BROWSER_CRASHED",
                "Browser terminated; navigate to recreate the session",
            )
        if not self.browser:
            try:
                if sys.platform != "linux":
                    raise AeroError(
                        "NETWORK_ISOLATION_UNAVAILABLE",
                        "Fidelity requires Linux network namespaces",
                    )
                self.playwright = sync_playwright().start()
                executable = self.playwright.chromium.executable_path
                if screenshot_batch and self.headless:
                    executable = _batch_executable(executable)
                launcher = self.launcher.create(executable)
                try:
                    self.browser = self.playwright.chromium.launch(
                        executable_path=launcher,
                        headless=self.headless,
                        timeout=15000,
                        args=[
                            "--disable-background-networking",
                            "--disable-extensions",
                            "--disable-quic",
                            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                        ],
                    )
                except PlaywrightError as exc:
                    raise AeroError(
                        "NETWORK_ISOLATION_UNAVAILABLE",
                        "Isolated browser could not be started",
                    ) from exc
            except (AeroError, PlaywrightError):
                self.close()
                raise

    def _capture_child(self) -> "FidelityEngine":
        if self._broker_executor is None:
            self._broker_executor = ThreadPoolExecutor(
                max_workers=24, thread_name_prefix="aero-broker"
            )
            self._owns_executor = True
        child = FidelityEngine(policy=self.policy)
        child.browser = self.browser
        child._broker_executor = self._broker_executor
        child._broker_slots = asyncio.Semaphore(6)
        return child

    def capture_isolated(
        self, url: str, *, viewport: tuple[int, int] | None, full_page: bool
    ) -> bytes:
        """Borrow the process only. Each capture owns its broker and page state."""
        if self.browser is None or self.current_context is not None:
            raise AeroError(
                "INVALID_ARGUMENT", "A dedicated screenshot batch is required"
            )
        child = self._capture_child()
        try:
            child.policy.validate(url)
            page = child._ensure_page()
            if viewport is not None:
                child._resize(page, viewport)
            try:
                page.goto(
                    url,
                    wait_until="load" if full_page else "domcontentloaded",
                    timeout=20000,
                )
            except PlaywrightError:
                raise child._network_errors.get(page) or AeroError(
                    "NAVIGATION_FAILED", "Screenshot navigation failed"
                ) from None
            if error := child._network_errors.get(page):
                raise error
            png = child.screenshot(full_page=full_page)
        finally:
            child.browser = None
            child.close()
        if self.browser.contexts:
            raise AeroError("CLEANUP_FAILED", "Screenshot context did not close")
        return png

    async def _capture_page(self, page: Any, url: str, full_page: bool) -> bytes:
        from playwright.async_api import CDPSession as AsyncCDPSession
        from playwright.async_api import Page as AsyncPage

        await asyncio.get_running_loop().run_in_executor(
            self._broker_executor, self.policy.validate, url
        )
        try:
            target = AsyncPage(page._impl_obj)
            await target.goto(
                url,
                wait_until="load" if full_page else "domcontentloaded",
                timeout=20000,
            )
        except PlaywrightError:
            raise self._network_errors.get(page) or AeroError(
                "NAVIGATION_FAILED", "Screenshot navigation failed"
            ) from None
        if error := self._network_errors.get(page):
            raise error
        try:
            # Use the page's existing CDP session on Playwright's event loop.
            # Its lifetime belongs to the broker, including during cancellation.
            client = AsyncCDPSession(self._brokers[page]._impl_obj)
            frame = (await client.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
            world = await client.send(
                "Page.createIsolatedWorld",
                {
                    "frameId": frame,
                    "worldName": "AeroBrowse paint",
                },
            )
            for attempt in range(2):
                if attempt:
                    await target.wait_for_load_state("load", timeout=20000)
                ready = await client.send(
                    "Runtime.evaluate",
                    {
                        "expression": _paint_script(full_page),
                        "contextId": world["executionContextId"],
                        "returnByValue": True,
                        "awaitPromise": True,
                    },
                )
                if ready.get("exceptionDetails"):
                    raise AeroError("SCREENSHOT_FAILED", "Paint readiness failed")
                if ready.get("result", {}).get("value") is True:
                    break
            else:
                raise AeroError("SCREENSHOT_FAILED", "Paint readiness timed out")
            clip = None
            if full_page:
                metrics = await client.send("Page.getLayoutMetrics")
                clip = _capture_clip(metrics["cssContentSize"])
            image = await _fast_png(client, clip, self.policy.limits.response_bytes)
            if image is None:
                image = await target.screenshot(
                    type="png", full_page=full_page, clip=clip, timeout=5000
                )
        except PlaywrightError:
            raise AeroError("SCREENSHOT_FAILED", "Chromium capture failed") from None
        return self._check_png_size(image)

    def _start_capture(
        self, index: int, url: str, viewport: tuple[int, int] | None, full_page: bool
    ) -> None:
        child = self._capture_child()
        try:
            page = child._ensure_page()
            if viewport is not None:
                child._resize(page, viewport)
            # Run navigation on Playwright's owning loop, alongside its CDP callbacks.
            task = self.browser._loop.create_task(
                child._capture_page(page, url, full_page)
            )
            self._captures[task] = index, child
        except BaseException:
            child.browser = None
            child.close()
            raise

    def _cancel_captures(self) -> None:
        if not self._captures:
            return
        captures, self._captures = self._captures, {}
        for task in captures:
            task.cancel()

        async def drain() -> None:
            await asyncio.gather(*captures, return_exceptions=True)

        try:
            self.browser._sync(drain())
        finally:
            for _, child in captures.values():
                child.browser = None
                child.close()

    def capture_next(
        self,
        additions: list[tuple[int, str]],
        *,
        concurrency: int,
        viewport: tuple[int, int] | None,
        full_page: bool,
    ) -> tuple[int, bytes]:
        """Fill available slots and return one PNG, keeping each IPC reply bounded."""
        from aerobrowse.screenshots import validate_concurrency, validate_options

        validate_concurrency(concurrency)
        validate_options(full_page, viewport)
        if (
            self.browser is None
            or self.current_context is not None
            or not (1 <= len(self._captures) + len(additions) <= concurrency)
        ):
            raise AeroError("INVALID_ARGUMENT", "Invalid screenshot window")
        try:
            for index, url in additions:
                self._start_capture(index, url, viewport, full_page)
            done, _ = self.browser._sync(
                asyncio.wait(self._captures, return_when=asyncio.FIRST_COMPLETED)
            )
            # Surface a sibling's failure before delivering any more output.
            for task in done:
                task.result()
            task = next(t for t in self._captures if t in done)
            index, child = self._captures.pop(task)
            context = child.current_context
            png = task.result()
            child.browser = None
            child.close()
            if context in self.browser.contexts:
                raise AeroError("CLEANUP_FAILED", "Screenshot context did not close")
            return index, png
        except BaseException:
            self._cancel_captures()
            raise

    def _ensure_page(self) -> Any:
        self.start_browser()
        if self.current_context is None:
            try:
                self.current_context = self.browser.new_context(
                    accept_downloads=False,
                    service_workers="allow",
                    viewport={"width": 1280, "height": 800},
                )
                self.current_context.route("**/*", self._worker_route)
                self.current_context.set_default_timeout(5000)
                from aerobrowse.websocket_broker import WebSocketBroker

                self._websockets = WebSocketBroker(self.transport)
                self.current_context.on("page", self._new_page)
                self.current_page = self._open_page()
            except (AeroError, PlaywrightError):
                self.close()
                raise
        if self.current_page is None or self.current_page.is_closed():
            self.current_page = self._open_page()
        return self.current_page

    async def _broker_request(self, request: Any, headers: dict[str, str]) -> Any:
        executor = self._broker_executor
        if self._broker_slots is None:
            self._broker_slots = asyncio.Semaphore(8)
        async with self._broker_slots:
            # Viewport capture may close a child while offscreen requests queue.
            if executor is not None and self.browser is None:
                raise asyncio.CancelledError
            send = partial(
                self.transport._browser_request,
                request.url,
                method=request.method,
                headers=headers,
                body=request.post_data_buffer or b"",
            )
            if executor is None:
                return await asyncio.to_thread(send)
            future = asyncio.get_running_loop().run_in_executor(executor, send)
            self._broker_pending.add(future)
            try:
                return await future
            finally:
                self._broker_pending.discard(future)

    async def _worker_route(self, route: Any) -> None:
        from playwright.async_api import Route as AsyncRoute

        async_route = AsyncRoute(route._impl_obj)
        request = route.request
        if request.service_worker is None:
            await async_route.fallback()
            return
        try:
            if (
                _redirect_count(request, self.policy.limits.redirects)
                > self.policy.limits.redirects
            ):
                raise AeroError("TOO_MANY_REDIRECTS", "Worker redirect limit exceeded")
            response = await self._broker_request(request, request.headers)
            await async_route.fulfill(
                status=response.status,
                headers=self._response_headers(response),
                body=response.body,
            )
        except AeroError:
            await async_route.abort("blockedbyclient")
        except PlaywrightError:
            await async_route.abort("blockedbyclient")

    def _new_page(self, page: Any) -> None:
        # Only explicit API-created blank tabs are admitted. Page-created popups
        # remain denied even when the context already owns multiple tabs.
        if not self._creating_page or page.opener() is not None:
            page.close()
        else:
            self._pending_pages.append(page)

    def _open_page(self) -> Any:
        if len(self._tabs) >= self.max_tabs:
            raise AeroError("TAB_LIMIT", "Maximum browser tabs reached")
        self._creating_page = True
        try:
            page = self.current_context.new_page()

            self._brokers[page] = install_broker(
                page,
                self._broker,
                self._broker_failed,
                max_body_bytes=self.policy.limits.browser_body_bytes,
            )
            self._websockets.install(page, self._brokers[page])
        except PlaywrightError:
            pending, self._pending_pages = self._pending_pages, []
            for candidate in pending:
                if not candidate.is_closed():
                    candidate.close()
            raise
        finally:
            self._creating_page = False
        # A concurrent noopener popup can also have no opener. Only the exact
        # page returned by the explicit context call is admitted into the map.
        pending, self._pending_pages = self._pending_pages, []
        for candidate in pending:
            if candidate != page and not candidate.is_closed():
                candidate.close()
        if page.is_closed():
            raise AeroError("TAB_FAILED", "Browser rejected the new tab")
        tab_id = uuid.uuid4().hex
        self._tabs[tab_id] = page
        diagnostics = PageDiagnostics(page, self._brokers[page])
        self._diagnostics[page] = diagnostics
        self._brokers[page].on("Page.frameNavigated", diagnostics.frame_navigated)
        self._brokers[page].send("Page.enable")
        page.on("close", lambda closed_page: self._tab_closed(tab_id, closed_page))
        return page

    def _tab_closed(self, tab_id: str, page: Any) -> None:
        self._brokers.pop(page, None)
        self._network_errors.pop(page, None)
        self._diagnostics.pop(page, None)
        self._tabs.pop(tab_id, None)
        if page == self.current_page:
            self._invalidate()
            self.current_page = None

    def _tab(self, tab_id: str) -> Any:
        if not isinstance(tab_id, str) or not re.fullmatch(r"[0-9a-f]{32}", tab_id):
            raise AeroError("INVALID_TAB_ID", "Use an opaque tab ID from browser_tabs")
        page = self._tabs.get(tab_id)
        if page is None or page.is_closed():
            raise AeroError("TAB_NOT_FOUND", "Tab does not exist in this session")
        return page

    def _diagnostic_read(self, operation: str, limit: int) -> dict[str, Any]:
        try:
            validate_limit(limit)
            page = self.current_page
            if page is None or page.is_closed():
                raise AeroError(
                    "NO_ACTIVE_PAGE", "Navigate before inspecting diagnostics"
                )
            # A protocol roundtrip dispatches queued events without running page code.
            self._brokers[page].send("Page.getFrameTree")
            return getattr(self._diagnostics[page], operation)(limit)
        except AeroError as exc:
            return exc.result()
        except PlaywrightError:
            return AeroError(
                "DIAGNOSTICS_FAILED", "Could not read page diagnostics"
            ).result()

    def network_requests(self, limit: int = 50) -> dict[str, Any]:
        return self._diagnostic_read("network_requests", limit)

    def console_messages(self, limit: int = 50) -> dict[str, Any]:
        return self._diagnostic_read("console_messages", limit)

    def _active_tab_id(self) -> str | None:
        return next(
            (key for key, page in self._tabs.items() if page == self.current_page), None
        )

    def tabs(self) -> dict[str, Any]:
        return {
            "success": True,
            "engine": "fidelity",
            "active_tab_id": self._active_tab_id(),
            "tabs": [
                {"tab_id": key, "url": page.url, "active": page == self.current_page}
                for key, page in self._tabs.items()
                if not page.is_closed()
            ],
            "max_tabs": self.max_tabs,
        }

    def new_tab(self, url: str) -> dict[str, Any]:
        try:
            # Reject disallowed destinations before allocating any browser resources.
            self.policy.validate(url)
            if not self.browser:
                self._ensure_page()
            else:
                page = self._open_page()
                self._invalidate()
                self.current_page = page
            return self.navigate(url)
        except AeroError as exc:
            return exc.result()
        except PlaywrightError:
            return AeroError("TAB_FAILED", "Could not create browser tab").result()

    def switch_tab(self, tab_id: str) -> dict[str, Any]:
        try:
            page = self._tab(tab_id)
            self._invalidate()
            self.current_page = page
            return self.snapshot()
        except AeroError as exc:
            return exc.result()

    def close_tab(self, tab_id: str) -> dict[str, Any]:
        try:
            page = self._tab(tab_id)
            self._invalidate()
            page.close()
            if self.current_page is None and self._tabs:
                self.current_page = next(iter(self._tabs.values()))
            if self.current_page is not None:
                result = self.snapshot()
                result["closed_tab_id"] = tab_id
                return result
            return {**self.tabs(), "closed_tab_id": tab_id, "tab_id": None, "url": None}
        except AeroError as exc:
            return exc.result()
        except PlaywrightError:
            return AeroError("TAB_FAILED", "Could not close browser tab").result()

    def _history(self, direction: str) -> dict[str, Any]:
        page = self.current_page
        try:
            if not self.current_page or self.current_page.is_closed():
                raise AeroError("NO_ACTIVE_PAGE", "Navigate before using history")
            page = self._ensure_page()
            self._invalidate()
            self._network_errors.pop(page, None)
            # CDP distinguishes same-document history from an absent entry;
            # Playwright returns None for both cases.
            client = self.current_context.new_cdp_session(page)
            try:
                history = client.send("Page.getNavigationHistory")
            finally:
                client.detach()
            target = history["currentIndex"] + (-1 if direction == "back" else 1)
            if not 0 <= target < len(history["entries"]):
                raise AeroError(
                    "HISTORY_UNAVAILABLE", "No history entry in this direction"
                )
            self.policy.validate(history["entries"][target]["url"])
            if direction == "back":
                page.go_back(wait_until="domcontentloaded", timeout=20000)
            else:
                page.go_forward(wait_until="domcontentloaded", timeout=20000)
            if error := self._network_errors.get(page):
                raise error
            return self.snapshot()
        except AeroError as exc:
            return exc.result()
        except PlaywrightError:
            return (
                self._network_errors.get(page)
                or AeroError("NAVIGATION_FAILED", "History navigation failed")
            ).result()

    def back(self) -> dict[str, Any]:
        return self._history("back")

    def forward(self) -> dict[str, Any]:
        return self._history("forward")

    def reload(self) -> dict[str, Any]:
        try:
            if not self.current_page or self.current_page.is_closed():
                raise AeroError("NO_ACTIVE_PAGE", "Navigate before reloading")
            self._invalidate()
            self._network_errors.pop(self.current_page, None)
            self.current_page.reload(wait_until="domcontentloaded", timeout=20000)
            if error := self._network_errors.get(self.current_page):
                raise error
            return self.snapshot()
        except AeroError as exc:
            return exc.result()
        except PlaywrightError:
            self._invalidate()
            return AeroError(
                "NAVIGATION_FAILED", "Reload failed; request a fresh snapshot"
            ).result()

    def _broker_failed(self, page: Any, error: AeroError, main_frame: bool) -> None:
        # A failed image/script/iframe request does not invalidate the document.
        # Keep errors attached to the exact tab and only propagate top-level errors.
        if main_frame:
            self._network_errors[page] = error

    def _broker(self, route: Any) -> Any:
        if not hasattr(route, "fulfill_async"):
            return self._broker_sync(route)
        return self._broker_async(route)

    def _broker_sync(self, route: Any) -> None:
        try:
            request = route.request
            if (
                _redirect_count(request, self.policy.limits.redirects)
                > self.policy.limits.redirects
            ):
                raise AeroError("TOO_MANY_REDIRECTS", "Browser redirect limit exceeded")
            if self.block_heavy and request.resource_type in {"image", "media", "font"}:
                route.abort("blockedbyclient")
                return
            response = self.transport._browser_request(
                request.url,
                method=request.method,
                headers=request.all_headers(),
                body=request.post_data_buffer or b"",
            )
            headers = self._response_headers(response)
            route.fulfill(status=response.status, headers=headers, body=response.body)
        except AeroError as exc:
            self._broker_failed(route.request.page, exc, route.request.is_main_frame)
            route.abort("blockedbyclient")
        except PlaywrightError:
            log.warning(
                "broker_route_closed", extra={"error_code": "BROWSER_ROUTE_CLOSED"}
            )

    @staticmethod
    def _response_headers(response: Any) -> dict[str, str]:
        headers = {
            key: value
            for key, value in response.headers.items()
            if key
            not in {
                "content-length",
                "transfer-encoding",
                "connection",
                "content-encoding",
                "set-cookie",
            }
        }
        if response.set_cookies:
            headers["set-cookie"] = "\n".join(response.set_cookies)
        return headers

    async def _broker_async(self, route: Any) -> None:
        try:
            request = route.request
            if (
                _redirect_count(request, self.policy.limits.redirects)
                > self.policy.limits.redirects
            ):
                raise AeroError("TOO_MANY_REDIRECTS", "Browser redirect limit exceeded")
            if self.block_heavy and request.resource_type in {"image", "media", "font"}:
                await route.abort_async()
                return
            # Chromium chooses credentials for the intercepted destination.
            response = await self._broker_request(request, request.all_headers())
            headers = self._response_headers(response)
            await route.fulfill_async(
                status=response.status, headers=headers, body=response.body
            )
        except AeroError as exc:
            self._broker_failed(route.request.page, exc, route.request.is_main_frame)
            await route.abort_async()
        except PlaywrightError:
            log.warning(
                "broker_route_closed", extra={"error_code": "BROWSER_ROUTE_CLOSED"}
            )

    def navigate(
        self,
        url: str,
        wait_until: str = "domcontentloaded",
        timeout_ms: int = 20000,
        *,
        viewport: tuple[int, int] | None = None,
    ) -> dict[str, Any]:
        start = time.monotonic()
        page = self.current_page
        try:
            if (
                wait_until not in {"commit", "domcontentloaded", "load", "networkidle"}
                or not 1 <= timeout_ms <= 30000
            ):
                raise AeroError(
                    "INVALID_ARGUMENT", "Invalid navigation wait or timeout"
                )
            self.policy.validate(url)
            self._invalidate()
            page = self._ensure_page()
            if viewport is not None:
                self._resize(page, viewport)
            self._network_errors.pop(page, None)
            deadline = time.monotonic() + timeout_ms / 1000
            page.goto(url, wait_until=wait_until, timeout=timeout_ms)
            if error := self._network_errors.get(page):
                raise error
            return self.snapshot(
                elapsed_ms=(time.monotonic() - start) * 1000,
                navigation_deadline=deadline
                if wait_until == "domcontentloaded"
                else None,
            )
        except AeroError as exc:
            return {**exc.result(), "engine": "fidelity"}
        except PlaywrightError:
            error = self._network_errors.get(page) or AeroError(
                "NAVIGATION_FAILED", "Browser navigation failed"
            )
            if page in self._network_errors and not page.url.startswith(
                "chrome-error:"
            ):
                # The failed goto can return before Chromium commits its error page.
                # Drain that commit so it cannot interrupt the next navigation.
                try:
                    page.wait_for_event(
                        "framenavigated",
                        predicate=lambda frame: (
                            frame == page.main_frame
                            and frame.url.startswith("chrome-error:")
                        ),
                        timeout=min(timeout_ms, 1000),
                    )
                except PlaywrightError:
                    pass
            log.warning("navigation_failed", extra={"error_code": error.code})
            return {**error.result(), "engine": "fidelity"}

    def _invalidate(self) -> None:
        self.generation = ""
        if self._action_context is not None:
            try:
                self._action_context.close()
            except PlaywrightError:
                log.debug("action_context_close_after_navigation")
            self._action_context = None

    def snapshot(
        self, elapsed_ms: float = 0.0, *, navigation_deadline: float | None = None
    ) -> dict[str, Any]:
        try:
            if not self.current_page or self.current_page.is_closed():
                raise AeroError(
                    "NO_ACTIVE_PAGE", "Navigate before requesting a snapshot"
                )
            capture_start = time.monotonic()
            page = self._ensure_page()
            self._invalidate()
            self._action_context = ActionContext(page)
            self.generation = uuid.uuid4().hex
            wait_ms = (
                max(0, int((navigation_deadline - time.monotonic()) * 1000))
                if navigation_deadline is not None
                else 0
            )
            live = self._action_context.snapshot(
                self.generation, self.policy.limits.response_bytes, wait_ms=wait_ms
            )
            if navigation_deadline is not None:
                elapsed_ms += (time.monotonic() - capture_start) * 1000
            if live.get("error"):
                self._invalidate()
                raise AeroError("HTML_TOO_LARGE", "Rendered document exceeds limit")
            if not live["url"].startswith(("http://", "https://")):
                raise AeroError(
                    "NAVIGATION_FAILED", "Browser has no supported live HTTP document"
                )
            if error := self._network_errors.get(page):
                raise error
            html = live["html"]
            if len(html.encode("utf-8")) > self.policy.limits.response_bytes:
                self._invalidate()
                raise AeroError("HTML_TOO_LARGE", "Rendered document exceeds limit")
            parsed = self.pruner.prune(
                html, base_url=live["url"], live_actions=live["actions"]
            )
            parsed.update(
                success=True,
                url=live["url"],
                engine="fidelity",
                actions=live["actions"],
                generation=self.generation,
                elapsed_ms=round(elapsed_ms, 2),
                input_mode="synthetic_dom",
                tab_id=self._active_tab_id(),
            )
            parsed.update(measure_output(parsed))
            return parsed
        except AeroError as exc:
            return {**exc.result(), "engine": "fidelity"}
        except PlaywrightError:
            self._invalidate()
            return AeroError("SNAPSHOT_FAILED", "Browser snapshot failed").result()

    def _validate_action(self, action_id: str, generation: str | None) -> None:
        if not isinstance(action_id, str) or not re.fullmatch(
            r"[0-9a-f]{32}:[1-9][0-9]{0,5}", action_id
        ):
            raise AeroError(
                "INVALID_ACTION_ID", "Use an action ID returned by the active snapshot"
            )
        if generation is not None and generation != self.generation:
            raise AeroError(
                "STALE_ACTION_ID", "Snapshot generation is no longer active"
            )
        if not action_id.startswith(self.generation + ":"):
            raise AeroError("STALE_ACTION_ID", "Action ID is no longer active")

    def perform(
        self,
        operation: str,
        action_id: str,
        value: Any = None,
        generation: str | None = None,
    ) -> dict[str, Any]:
        try:
            self._validate_action(action_id, generation)
            self._ensure_page()
            if (
                isinstance(value, str)
                and len(value.encode()) > self.policy.limits.body_bytes
            ):
                raise AeroError("REQUEST_TOO_LARGE", "Action value exceeds limit")
            if operation == "upload":
                if not isinstance(value, dict) or set(value) != {
                    "name",
                    "data",
                    "mime_type",
                }:
                    raise AeroError("INVALID_ARGUMENT", "Use inline file data")
                value = upload_value(**value)
            if operation in {"fill", "select", "press"} and not isinstance(value, str):
                raise AeroError("INVALID_ARGUMENT", "Action requires a string")
            if operation == "check" and not isinstance(value, bool):
                raise AeroError("INVALID_ARGUMENT", "Check requires a boolean")
            if self._action_context is None:
                raise AeroError("STALE_ACTION_ID", "Request a current snapshot")
            result = self._action_context.perform(
                action_id, generation or self.generation, operation, value
            )
            if not result.get("success"):
                return result
            return self.snapshot()
        except AeroError as exc:
            return exc.result()
        except PlaywrightError:
            self._invalidate()
            return AeroError(
                "PAGE_NAVIGATED", "Browser document changed or terminated during action"
            ).result()

    def click(self, action_id: str, generation: str | None = None) -> dict[str, Any]:
        return self.perform("click", action_id, generation=generation)

    def fill(
        self, action_id: str, text: str, generation: str | None = None
    ) -> dict[str, Any]:
        return self.perform("fill", action_id, text, generation)

    def select(
        self, action_id: str, value: str, generation: str | None = None
    ) -> dict[str, Any]:
        return self.perform("select", action_id, value, generation)

    def scroll(self, x: int = 0, y: int = 600) -> dict[str, Any]:
        try:
            if (
                not isinstance(x, int)
                or not isinstance(y, int)
                or max(abs(x), abs(y)) > 10000
            ):
                raise AeroError("INVALID_ARGUMENT", "Scroll distance exceeds limit")
            if not self.current_page:
                raise AeroError("NO_ACTIVE_PAGE", "Navigate before scrolling")
            self._ensure_page().evaluate("([x,y]) => window.scrollBy(x,y)", [x, y])
            return self.snapshot()
        except AeroError as exc:
            return exc.result()
        except PlaywrightError:
            return AeroError("ACTION_FAILED", "Scroll failed").result()

    @staticmethod
    def _validate_wait(
        action_id: str | None,
        generation: str | None,
        timeout_ms: int,
        name: str | None,
        role: str | None,
    ) -> None:
        if type(timeout_ms) is not int or not 1 <= timeout_ms <= 30000:
            raise AeroError("INVALID_ARGUMENT", "Invalid wait timeout")
        if name is None:
            if action_id is None or role is not None:
                raise AeroError(
                    "INVALID_ARGUMENT", "Provide an action ID or exact accessible name"
                )
        elif (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > 512
            or action_id is not None
            or generation is not None
        ):
            raise AeroError(
                "INVALID_ARGUMENT",
                "Provide an action ID or bounded exact accessible name",
            )
        if role is not None and (
            not isinstance(role, str)
            or role
            not in {
                "button",
                "link",
                "textbox",
                "checkbox",
                "radio",
                "combobox",
                "switch",
                "menuitem",
            }
        ):
            raise AeroError("INVALID_ARGUMENT", "Unsupported discovery role")

    @staticmethod
    def _document_identity(session: Any) -> tuple[str, str | None]:
        frame = session.send("Page.getFrameTree")["frameTree"]["frame"]
        return frame["id"], frame.get("loaderId")

    def _check_document_identity(
        self, session: Any, identity: tuple[str, str | None]
    ) -> None:
        if self._document_identity(session) != identity:
            self._invalidate()
            raise AeroError(
                "PAGE_NAVIGATED",
                "Document changed during wait; request a fresh snapshot",
            )

    def _discover_control(
        self, page: Any, session: Any, name: str, role: str | None, timeout_ms: int
    ) -> dict[str, Any]:
        identity = self._document_identity(session)
        deadline = time.monotonic() + timeout_ms / 1000
        while True:
            self._check_document_identity(session, identity)
            snapshot = self.snapshot()
            self._check_document_identity(session, identity)
            if not snapshot.get("success"):
                return snapshot
            matches = [
                a["id"]
                for a in snapshot["actions"]
                if a["accessible_name"] == name
                and a["executable"]
                and (role is None or a["role"] == role)
            ]
            if matches:
                snapshot["wait"] = {"matched_action_ids": matches}
                snapshot.update(measure_output(snapshot))
                return snapshot
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AeroError(
                    "WAIT_TIMEOUT",
                    "No matching enabled control appeared before the deadline",
                )
            page.wait_for_timeout(min(50, remaining * 1000))

    def wait(
        self,
        action_id: str | None = None,
        generation: str | None = None,
        timeout_ms: int = 5000,
        *,
        name: str | None = None,
        role: str | None = None,
    ) -> dict[str, Any]:
        """Validate an existing ID, or discover an enabled control by exact name."""
        try:
            self._validate_wait(action_id, generation, timeout_ms, name, role)
            if name is None:
                return self.perform("wait", str(action_id), generation=generation)
            if not self.current_page or self.current_page.is_closed():
                raise AeroError("NO_ACTIVE_PAGE", "Navigate before waiting")
            page = self._ensure_page()
            session = page.context.new_cdp_session(page)
            try:
                return self._discover_control(page, session, name, role, timeout_ms)
            finally:
                try:
                    session.detach()
                except PlaywrightError:
                    log.debug("wait_context_closed")
        except AeroError as exc:
            return exc.result()
        except PlaywrightError:
            self._invalidate()
            return AeroError(
                "PAGE_NAVIGATED", "Document changed or browser terminated during wait"
            ).result()

    @staticmethod
    def _resize(page: Any, viewport: tuple[int, int]) -> None:
        from aerobrowse.screenshots import validate_options

        validate_options(False, viewport)
        page.set_viewport_size({"width": viewport[0], "height": viewport[1]})

    def screenshot(
        self, *, full_page: bool = False, viewport: tuple[int, int] | None = None
    ) -> bytes:
        from aerobrowse.screenshots import validate_options

        validate_options(full_page, viewport)
        if not self.current_page:
            raise AeroError("NO_ACTIVE_PAGE", "Navigate before taking a screenshot")
        page = self._ensure_page()
        try:
            if viewport is not None:
                self._resize(page, viewport)
            world = ActionContext(
                page, world_name="AeroBrowse paint", install_actions=False
            )
            try:
                script = _paint_script(full_page)
                if world._evaluate(script, await_promise=True) is False:
                    page.wait_for_load_state("load", timeout=20000)
                    if world._evaluate(script, await_promise=True) is not True:
                        raise AeroError(
                            "SCREENSHOT_FAILED", "Paint readiness timed out"
                        )
            finally:
                world.close()
            clip = None
            if full_page:
                client = page.context.new_cdp_session(page)
                try:
                    size = client.send("Page.getLayoutMetrics")["cssContentSize"]
                finally:
                    client.detach()
                clip = _capture_clip(size)
            image = None
            if self._broker_executor is not None:
                from playwright.async_api import CDPSession as AsyncCDPSession

                session = AsyncCDPSession(self._brokers[page]._impl_obj)
                image = self.browser._sync(
                    _fast_png(session, clip, self.policy.limits.response_bytes)
                )
            if image is None:
                image = page.screenshot(
                    type="png", full_page=full_page, clip=clip, timeout=5000
                )
        except PlaywrightError:
            raise AeroError("SCREENSHOT_FAILED", "Chromium capture failed") from None
        return self._check_png_size(image)

    def _check_png_size(self, image: bytes) -> bytes:
        if len(image) > self.policy.limits.response_bytes:
            raise AeroError("RESPONSE_TOO_LARGE", "Screenshot exceeds limit")
        return image

    def pdf(self, landscape: bool = False) -> bytes:
        if not isinstance(landscape, bool):
            raise AeroError("INVALID_ARGUMENT", "landscape must be a boolean")
        if not self.current_page or self.current_page.is_closed():
            raise AeroError("NO_ACTIVE_PAGE", "Navigate before exporting PDF")
        data = self.current_page.pdf(
            format="A4", landscape=landscape, print_background=True
        )
        if len(data) > self.policy.limits.response_bytes:
            raise AeroError("RESPONSE_TOO_LARGE", "PDF exceeds response limit")
        return data

    def evaluate(self, expression: str, timeout_ms: int = 1000) -> dict[str, Any]:
        if not isinstance(expression, str) or not expression.strip():
            raise AeroError("INVALID_ARGUMENT", "Supply a JavaScript expression")
        if len(expression.encode("utf-8")) > self.policy.limits.body_bytes:
            raise AeroError("REQUEST_TOO_LARGE", "Expression exceeds request limit")
        if type(timeout_ms) is not int or not 1 <= timeout_ms <= 5000:
            raise AeroError("INVALID_ARGUMENT", "timeout_ms must be between 1 and 5000")
        if not self.current_page or self.current_page.is_closed():
            raise AeroError("NO_ACTIVE_PAGE", "Navigate before evaluating JavaScript")
        page = self.current_page
        session = page.context.new_cdp_session(page)
        limit = min(self.policy.limits.response_bytes, 1_000_000)
        # Serialize inside Chromium to bound the CDP payload before IPC.
        wrapped = (
            "(()=>{const value=(" + expression + ");"
            "if(value===undefined || (value && typeof value.then==='function'))"
            "return {error:'UNSUPPORTED_RESULT'};"
            "const data=JSON.stringify(value);"
            "if(data===undefined)return {error:'UNSUPPORTED_RESULT'};"
            "if(data.length>" + str(limit) + ")return {error:'RESPONSE_TOO_LARGE'};"
            "return {data};})()"
        )
        try:
            response = session.send(
                "Runtime.evaluate",
                {"expression": wrapped, "returnByValue": True, "timeout": timeout_ms},
            )
            if response.get("exceptionDetails"):
                raise AeroError("EVALUATION_FAILED", "JavaScript expression failed")
            value = response.get("result", {}).get("value", {})
            if value.get("error"):
                raise AeroError(value["error"], "JavaScript result cannot be returned")
            encoded = value.get("data")
            if not isinstance(encoded, str):
                raise AeroError(
                    "UNSUPPORTED_RESULT", "Expression must return JSON data"
                )
            if len(encoded.encode("utf-8")) > limit:
                raise AeroError("RESPONSE_TOO_LARGE", "JavaScript result exceeds limit")
            return {"success": True, "value": json.loads(encoded)}
        except PlaywrightError as exc:
            code = (
                "EVALUATION_TIMEOUT"
                if any(term in str(exc).lower() for term in ("timed out", "terminated"))
                else "EVALUATION_FAILED"
            )
            raise AeroError(code, "JavaScript evaluation did not complete") from exc
        finally:
            self._invalidate()
            try:
                session.detach()
            except PlaywrightError:
                pass

    def storage(
        self,
        area: str = "local",
        action: str = "get",
        key: str | None = None,
        value: str | None = None,
    ) -> dict[str, Any]:
        if area not in {"local", "session"} or action not in {
            "get",
            "set",
            "remove",
            "clear",
        }:
            raise AeroError("INVALID_ARGUMENT", "Invalid storage area or action")
        if action in {"set", "remove"} and not isinstance(key, str):
            raise AeroError("INVALID_ARGUMENT", "This storage action requires a key")
        if key is not None and not isinstance(key, str):
            raise AeroError("INVALID_ARGUMENT", "Storage key must be a string")
        if action == "set" and not isinstance(value, str):
            raise AeroError("INVALID_ARGUMENT", "Storage value must be a string")
        if len(json.dumps([key, value]).encode()) > self.policy.limits.body_bytes:
            raise AeroError("REQUEST_TOO_LARGE", "Storage input exceeds limit")
        if not self.current_page or self.current_page.is_closed():
            raise AeroError("NO_ACTIVE_PAGE", "Navigate before accessing storage")
        context = ActionContext(self.current_page, world_name="AeroBrowse storage")
        args = json.dumps({"key": key, "value": value, "action": action})
        limit = min(self.policy.limits.response_bytes, 1_000_000)
        expression = (
            "(()=>{const s=window." + area + "Storage,a=" + args + ";"
            "if(a.action==='set')s.setItem(a.key,a.value);"
            "if(a.action==='remove')s.removeItem(a.key);"
            "if(a.action==='clear')s.clear();"
            "let value=null;"
            "if(a.action==='get')value=a.key===null?Object.fromEntries(Object.entries(s)):s.getItem(a.key);"
            "const data=JSON.stringify(value);return data.length>"
            + str(limit)
            + "?{error:true}:{data};})()"
        )
        try:
            result = context._evaluate(expression)
            data = result.get("data", "")
            if result.get("error") or len(data.encode("utf-8")) > limit:
                raise AeroError("RESPONSE_TOO_LARGE", "Storage result exceeds limit")
            return {
                "success": True,
                "origin": "/".join(self.current_page.url.split("/", 3)[:3]),
                "area": area,
                "value": json.loads(data),
            }
        finally:
            context.close()
            if action != "get":
                self._invalidate()

    def authorization(self, origin: str, value: str | None = None) -> dict[str, Any]:
        return self.transport.authorization(origin, value)

    def upload(
        self,
        action_id: str,
        name: str,
        data: str,
        mime_type: str = "application/octet-stream",
        generation: str | None = None,
    ) -> dict[str, Any]:
        return self.perform(
            "upload", action_id, upload_value(name, data, mime_type), generation
        )

    def _portable(
        self, arguments: dict[str, Any], *, transfer: bool = False
    ) -> dict[str, Any]:
        if not self.current_page or self.current_page.is_closed():
            raise AeroError("NO_ACTIVE_PAGE", "Navigate before accessing portable data")
        context = ActionContext(
            self.current_page,
            world_name="AeroBrowse actions" if transfer else "AeroBrowse portable data",
            install_actions=not transfer,
        )
        try:
            result = context.session.send(
                "Runtime.evaluate",
                {
                    "expression": "(" + RUNTIME + ")(" + json.dumps(arguments) + ")",
                    "contextId": context.context_id,
                    "returnByValue": True,
                    "awaitPromise": True,
                },
            )
            if result.get("exceptionDetails"):
                raise AeroError(
                    "PORTABLE_DATA_FAILED", "Portable data operation failed"
                )
            value = result["result"]["value"]
            if value.get("error"):
                raise AeroError(value["error"], "Portable data operation rejected")
            return value
        finally:
            context.close()

    def transfer(
        self,
        action: str,
        transfer_id: str | None = None,
        name: str | None = None,
        size: int | None = None,
        mime_type: str = "application/octet-stream",
        data: str | None = None,
        offset: int = 0,
        url: str | None = None,
        action_id: str | None = None,
        generation: str | None = None,
    ) -> dict[str, Any]:
        if action == "upload_begin":
            if not isinstance(name, str):
                raise AeroError("INVALID_ARGUMENT", "File name is required")
            upload_value(name, "", mime_type)
        if action in {"download_begin", "download_stream_begin"}:
            if not isinstance(url, str):
                raise AeroError("INVALID_ARGUMENT", "Download URL is required")
            self.policy.validate(url)
        result = self._portable(
            {
                "operation": "transfer",
                "action": action,
                "transfer_id": transfer_id,
                "name": name,
                "size": size,
                "mime_type": mime_type,
                "data": data,
                "offset": offset,
                "url": url,
                "action_id": action_id,
                "generation": generation or self.generation,
            },
            transfer=True,
        )
        if action == "upload_finish":
            return self.snapshot()
        return result

    def download(self, url: str) -> dict[str, Any]:
        self.policy.validate(url)
        return self._portable({"operation": "download", "url": url})

    def session_state(
        self, action: str = "export", state: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if action not in {"export", "import"} or (
            action == "export" and state is not None
        ):
            raise AeroError(
                "INVALID_ARGUMENT", "Use export or import with explicit state"
            )
        cookies = state_cookies(state) if action == "import" else []
        value = self._portable(
            {"operation": "session_state", "action": action, "state": state}
        )
        page = self.current_page
        if action == "import":
            session = self.current_context.new_cdp_session(page)
            token = value["token"]
            origin = value["origin"]
            host = urlsplit(origin).hostname
            touched = []
            try:
                previous = session.send("Network.getAllCookies")["cookies"]
                self._portable({"action": "apply", "token": token})
                for cookie in cookies:
                    self._portable({"action": "check", "token": token})
                    touched.append(cookie)
                    result = session.send(
                        "Network.setCookie", {**cookie, "url": origin + "/"}
                    )
                    if not result.get("success"):
                        raise AeroError(
                            "COOKIE_FAILED", "Portable cookie could not be restored"
                        )
                self._portable({"action": "commit", "token": token})
            except Exception as import_error:
                try:
                    for cookie in reversed(touched):
                        session.send(
                            "Network.deleteCookies",
                            {
                                "name": cookie["name"],
                                "domain": host,
                                "path": cookie["path"],
                            },
                        )
                        saved = next(
                            (
                                item
                                for item in previous
                                if (
                                    item["name"] == cookie["name"]
                                    and item["path"] == cookie["path"]
                                    and item["domain"] == host
                                    and "partitionKey" not in item
                                )
                            ),
                            None,
                        )
                        if saved:
                            restored = {
                                key: saved[key]
                                for key in (
                                    "name",
                                    "value",
                                    "path",
                                    "secure",
                                    "httpOnly",
                                    "sameSite",
                                    "priority",
                                    "sameParty",
                                    "sourceScheme",
                                    "sourcePort",
                                )
                                if key in saved
                            }
                            if saved["expires"] > 0:
                                restored["expires"] = saved["expires"]
                            parsed = urlsplit(origin)
                            scheme = (
                                "https"
                                if saved.get("sourceScheme") == "Secure"
                                else "http"
                            )
                            hostname = f"[{host}]" if ":" in host else host
                            port = saved.get("sourcePort", -1)
                            source = (
                                f"{scheme}://{hostname}:{port}/"
                                if port >= 0
                                else parsed.geturl() + "/"
                            )
                            result = session.send(
                                "Network.setCookie",
                                {
                                    **restored,
                                    "url": source,
                                },
                            )
                            if not result.get("success"):
                                raise AeroError(
                                    "STATE_ROLLBACK_FAILED", "Cookie rollback failed"
                                )
                    self._portable({"action": "rollback", "token": token})
                except Exception as rollback_error:
                    self.close()
                    raise AeroError(
                        "STATE_ROLLBACK_FAILED",
                        "State rollback failed and session was closed",
                    ) from rollback_error
                if isinstance(import_error, PlaywrightError):
                    raise AeroError(
                        "COOKIE_FAILED", "Portable cookie import failed"
                    ) from import_error
                raise
            finally:
                if self.browser:
                    session.detach()
            self._invalidate()
            return {"success": True, "origin": origin}
        state = value["value"]
        state["cookies"] = [
            {
                key: cookie[key]
                for key in ("name", "value", "path", "secure", "httpOnly", "sameSite")
            }
            for cookie in self.current_context.cookies([page.url])
            if not cookie["domain"].startswith(".") and "partitionKey" not in cookie
        ]
        if (
            len(state["cookies"]) > 100
            or len(
                json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode()
            )
            > LIMIT
        ):
            raise AeroError("RESPONSE_TOO_LARGE", "State exceeds portable limit")
        return {"success": True, "state": state}

    def cookies(
        self,
        action: str = "get",
        name: str | None = None,
        value: str | None = None,
    ) -> dict[str, Any]:
        if action not in {"get", "set", "clear"}:
            raise AeroError("INVALID_ARGUMENT", "Invalid cookie action")
        if name is not None and (
            not isinstance(name, str)
            or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name)
        ):
            raise AeroError("INVALID_ARGUMENT", "Cookie name is invalid")
        if action == "set" and (not name or not isinstance(value, str)):
            raise AeroError(
                "INVALID_ARGUMENT", "Setting a cookie requires name and value"
            )
        if value is not None and (
            not isinstance(value, str)
            or any(ord(c) < 33 or c in ';,"\\' for c in value)
        ):
            raise AeroError("INVALID_ARGUMENT", "Cookie value is invalid")
        if len(json.dumps([name, value]).encode()) > min(
            self.policy.limits.body_bytes, 4096
        ):
            raise AeroError("REQUEST_TOO_LARGE", "Cookie input exceeds limit")
        if not self.current_page or self.current_page.is_closed():
            raise AeroError("NO_ACTIVE_PAGE", "Navigate before accessing cookies")
        page = self.current_page
        context = page.context
        if action == "set":
            context.add_cookies([{"name": name, "value": value, "url": page.url}])
        cookies = [
            cookie
            for cookie in context.cookies([page.url])
            if name is None or cookie["name"] == name
        ]
        if action == "clear":
            for cookie in cookies:
                context.clear_cookies(
                    name=cookie["name"], domain=cookie["domain"], path=cookie["path"]
                )
            cookies = []
        if action != "get":
            self._invalidate()
        if len(json.dumps(cookies).encode()) > min(
            self.policy.limits.response_bytes, 1_000_000
        ):
            raise AeroError("RESPONSE_TOO_LARGE", "Cookie result exceeds limit")
        return {"success": True, "cookies": cookies}

    def close(self) -> None:
        self._cancel_captures()
        for future in self._broker_pending:
            future.cancel()
        if hasattr(self, "_websockets"):
            self._websockets.close()
        self._invalidate()
        for name in ("current_context", "browser", "playwright"):
            resource = getattr(self, name)
            setattr(self, name, None)
            if resource:
                try:
                    resource.stop() if name == "playwright" else resource.close()
                except PlaywrightError:
                    log.warning(
                        "browser_cleanup_failed", extra={"error_code": "CLEANUP_FAILED"}
                    )
        self.current_page = None
        self._tabs.clear()
        self._brokers.clear()
        self._diagnostics.clear()
        self._network_errors.clear()
        self._pending_pages.clear()
        self._broker_slots = None
        if self._owns_executor and self._broker_executor is not None:
            self._broker_executor.shutdown(wait=False, cancel_futures=True)
        self._broker_executor = None
        self._owns_executor = False
        self.transport.close()
        self.launcher.close()
