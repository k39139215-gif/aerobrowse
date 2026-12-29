"""Public synchronous SDK: one owned, bounded process worker per browser."""

import base64
import threading
import time
import uuid
from itertools import islice
from pathlib import Path
from typing import Any, Self

from aerobrowse.errors import AeroError
from aerobrowse.observability import Metrics, request_log
from aerobrowse.runtime import ProcessWorker, ResourceLimits, ResourcePool
from aerobrowse.security import NetworkPolicy
from aerobrowse.tokens import finish_response, prewarm


class AeroBrowser:
    def __init__(
        self,
        default_mode: str = "auto",
        *,
        policy: NetworkPolicy | None = None,
        resource_limits: ResourceLimits | None = None,
        request_timeout: float = 45,
    ):
        if default_mode not in {"auto", "turbo", "fidelity"}:
            raise ValueError("default_mode must be auto, turbo or fidelity")
        if not 0 < request_timeout <= 120:
            raise ValueError("request_timeout must be between zero and 120 seconds")
        self.default_mode = default_mode
        self.policy = policy or NetworkPolicy()
        self.session_id = uuid.uuid4().hex
        self.current_url: str | None = None
        self.active_engine: str | None = None
        self.tab_id: str | None = None
        self.request_timeout = request_timeout
        self._pool = ResourcePool(
            resource_limits or ResourceLimits.from_environment(),
            allow_networks=tuple(str(n) for n in self.policy.allow_networks),
            network_limits=self.policy.limits,
            default_mode=default_mode,
        )
        self._worker = ProcessWorker(self._pool)
        self._lock = threading.RLock()
        self._closed = False
        self._created = time.monotonic()
        self._telemetry = Metrics()

    def _call(self, operation: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        with self._lock:
            request_id, start = uuid.uuid4().hex, time.monotonic()
            if self._closed:
                return self._finish(
                    operation,
                    AeroError("RUNTIME_CLOSED", "Browser has been closed").result(),
                    request_id,
                    start,
                )
            if not self._pool.enforced and (
                self.default_mode == "fidelity" or kwargs.get("force_fidelity")
            ):
                return self._finish(
                    operation,
                    AeroError(
                        "RESOURCE_ISOLATION_UNAVAILABLE",
                        "Fidelity requires enforced aggregate quotas",
                    ).result(),
                    request_id,
                    start,
                )
            remaining = self._pool.limits.lifetime_seconds - (
                time.monotonic() - self._created
            )
            if remaining <= 0:
                self.close()
                return self._finish(
                    operation,
                    AeroError(
                        "SESSION_EXPIRED",
                        "Session lifetime exceeded; create a new browser",
                    ).result(),
                    request_id,
                    start,
                )
            expired = threading.Event()

            def timeout() -> None:
                expired.set()
                self._worker.terminate()

            timer = threading.Timer(min(self.request_timeout, remaining), timeout)
            timer.daemon = True
            timer.start()
            try:
                result = self._worker.call(
                    operation, args, kwargs, envelope=(request_id, self.session_id)
                )
            except AeroError as exc:
                result = exc.result()
                if exc.code.startswith("WORKER_"):
                    self.close()
            except (OSError, ValueError):
                self.close()
                result = AeroError(
                    "WORKER_CRASHED",
                    "Browser worker disconnected; create a new browser",
                ).result()
            finally:
                timer.cancel()
                timer.join()
            if expired.is_set():
                self.close()
                result = AeroError(
                    "TIMEOUT", "Request timed out; worker was terminated"
                ).result()
            return self._finish(operation, result, request_id, start, dispatched=True)

    def _finish(
        self,
        operation: str,
        result: dict[str, Any],
        request_id: str,
        start: float,
        *,
        dispatched: bool = False,
    ) -> dict[str, Any]:
        result = finish_response(result, request_id, self.session_id)
        duration_ms = (time.monotonic() - start) * 1000
        self._telemetry.observe(operation, result, duration_ms)
        self._telemetry.sample_memory([self._worker.pid])
        request_log(request_id, self.session_id, operation, result, duration_ms)
        if result.get("success"):
            self.current_url = result.get("url", self.current_url)
            self.active_engine = result.get("engine", self.active_engine)
            self.tab_id = result.get("tab_id", self.tab_id)
        elif (
            dispatched
            and operation == "navigate"
            and result["error"]["code"] != "INVALID_ARGUMENT"
        ):
            # Validation runs before navigation, so rejected options keep the page.
            self.current_url, self.active_engine = None, None
        return result

    def fetch(
        self,
        url: str,
        force_fidelity: bool = False,
        *,
        compact: bool = False,
        max_tokens: int | None = None,
        screenshot: str | Path | None = None,
        full_page: bool = False,
        viewport: tuple[int, int] | None = None,
    ) -> dict[str, Any]:
        """Navigate once. A PNG destination explicitly selects isolated Fidelity."""
        if screenshot is not None or full_page is not False or viewport is not None:
            from aerobrowse.screenshots import output_path, validate_options

            with self._lock:
                try:
                    validate_options(full_page, viewport)
                    if screenshot is None:
                        raise AeroError(
                            "INVALID_ARGUMENT", "Capture options require screenshot"
                        )
                    path = output_path(screenshot)
                    result = self._call(
                        "navigate",
                        url,
                        force_fidelity=True,
                        compact=compact,
                        max_tokens=max_tokens,
                        capture_viewport=viewport,
                    )
                    if result.get("success"):
                        self.screenshot(path, full_page=full_page)
                    return result
                except AeroError as exc:
                    return self._finish(
                        "screenshot", exc.result(), uuid.uuid4().hex, time.monotonic()
                    )
        prewarm()
        return self._call(
            "navigate",
            url,
            force_fidelity=force_fidelity,
            compact=compact,
            max_tokens=max_tokens,
        )

    def snapshot(
        self,
        *,
        compact: bool = False,
        max_tokens: int | None = None,
        cursor: str | None = None,
        since: str | None = None,
    ) -> dict[str, Any]:
        """With max_tokens, continue a capture by cursor or compare against its snapshot_id."""
        return self._call(
            "snapshot",
            compact=compact,
            max_tokens=max_tokens,
            cursor=cursor,
            since=since,
        )

    def perform(
        self,
        operation: str,
        action_id: str,
        value: Any = None,
        generation: str | None = None,
    ) -> dict[str, Any]:
        return self._call("perform", operation, action_id, value, generation)

    def click(self, action_id: str, generation: str | None = None) -> dict[str, Any]:
        return self._call("click", action_id, generation=generation)

    def fill(
        self, action_id: str, text: str, generation: str | None = None
    ) -> dict[str, Any]:
        return self._call("fill", action_id, text, generation=generation)

    def select(
        self, action_id: str, value: str, generation: str | None = None
    ) -> dict[str, Any]:
        return self._call("select", action_id, value, generation=generation)

    def scroll(self, x: int = 0, y: int = 600) -> dict[str, Any]:
        return self._call("scroll", x, y)

    def wait(
        self,
        action_id: str | None = None,
        generation: str | None = None,
        timeout_ms: int = 5000,
        *,
        name: str | None = None,
        role: str | None = None,
    ) -> dict[str, Any]:
        return self._call(
            "wait", action_id, generation, timeout_ms, name=name, role=role
        )

    @classmethod
    def screenshot_batch(
        cls,
        urls: list[str],
        directory: str | Path,
        *,
        concurrency: int = 1,
        block_resources: str | None = None,
        viewport: tuple[int, int] | None = None,
        full_page: bool = False,
        policy: NetworkPolicy | None = None,
        request_timeout: float = 45,
    ) -> dict[str, Any]:
        """Capture with fresh contexts and return file metadata in input order."""
        from aerobrowse.screenshots import (
            parse_resources,
            save_png,
            validate_concurrency,
            validate_options,
        )
        from aerobrowse.tokens import defer_output_measurement

        validate_options(full_page, viewport)
        validate_concurrency(concurrency)
        if block_resources is not None:
            parse_resources(block_resources)
        if (
            not isinstance(urls, list)
            or not urls
            or not all(isinstance(u, str) and u for u in urls)
        ):
            raise AeroError("INVALID_ARGUMENT", "Provide a nonempty list of URLs")
        root = Path(directory)
        try:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError:
            raise AeroError(
                "SCREENSHOT_WRITE_FAILED", "Cannot create screenshot directory"
            ) from None
        started = time.monotonic()
        pages: dict[int, dict[str, Any]] = {}
        with (
            cls(
                default_mode="fidelity", policy=policy, request_timeout=request_timeout
            ) as browser,
            defer_output_measurement(),
        ):
            # These internal replies carry binary data, not text snapshots.
            options = (
                {} if block_resources is None else {"block_resources": block_resources}
            )
            ready = browser._call("start_capture", **options)
            if not ready.get("success"):
                raise AeroError(ready["error"]["code"], ready["error"]["message"])
            boot_ms = (time.monotonic() - started) * 1000
            pending: dict[int, float] = {}
            inputs = enumerate(urls, 1)
            while len(pages) < len(urls):
                additions = list(islice(inputs, concurrency - len(pending)))
                pending.update((i, time.monotonic()) for i, _ in additions)
                if concurrency == 1:
                    index, url = additions[0]
                    result = browser._call(
                        "capture_url", url, viewport=viewport, full_page=full_page
                    )
                else:
                    result = browser._call(
                        "capture_next",
                        additions,
                        concurrency=concurrency,
                        viewport=viewport,
                        full_page=full_page,
                    )
                    index = result.get("index", 0)
                if not result.get("success"):
                    message = (
                        f"Screenshot {index} failed"
                        if index
                        else "Concurrent screenshot batch failed"
                    )
                    raise AeroError(result["error"]["code"], message)
                if type(index) is not int or index not in pending:
                    raise AeroError(
                        "WORKER_PROTOCOL_ERROR", "Unexpected screenshot index"
                    )
                path = root / f"{index:04d}.png"
                save_png(path, base64.b64decode(result["data"], validate=True))
                pages[index] = {
                    "file": path.name,
                    "elapsed_ms": (time.monotonic() - pending.pop(index)) * 1000,
                }
        return {
            "success": True,
            "engine": "fidelity",
            "boot_ms": boot_ms,
            "pages": [pages[i] for i in range(1, len(urls) + 1)],
            **({"blocked": result["blocked"]} if block_resources is not None else {}),
        }

    def screenshot(
        self,
        path: str | Path | None = None,
        *,
        full_page: bool = False,
        viewport: tuple[int, int] | None = None,
    ) -> bytes:
        """Return PNG bytes and optionally create a new local file."""
        from aerobrowse.screenshots import output_path, save_png, validate_options

        validate_options(full_page, viewport)
        target = output_path(path) if path is not None else None
        with self._lock:
            if self.active_engine == "turbo" and self.current_url:
                page = self._call(
                    "navigate",
                    self.current_url,
                    force_fidelity=True,
                    capture_viewport=viewport,
                )
                if not page.get("success"):
                    error = page["error"]
                    raise AeroError(error["code"], error["message"])
                viewport = None
            result = self._call("screenshot", full_page=full_page, viewport=viewport)
        if not result.get("success"):
            error = result["error"]
            raise AeroError(error["code"], error["message"])
        data = base64.b64decode(result["data"], validate=True)
        if target is not None:
            save_png(target, data)
        return data

    def tabs(self) -> dict[str, Any]:
        return self._call("tabs")

    def pdf(self, landscape: bool = False) -> bytes:
        result = self._call("pdf", landscape=landscape)
        if not result.get("success"):
            error = result["error"]
            raise AeroError(error["code"], error["message"])
        return base64.b64decode(result["data"], validate=True)

    def evaluate(self, expression: str, timeout_ms: int = 1000) -> dict[str, Any]:
        return self._call("evaluate", expression=expression, timeout_ms=timeout_ms)

    def network_requests(self, limit: int = 50) -> dict[str, Any]:
        return self._call("network_requests", limit=limit)

    def console_messages(self, limit: int = 50) -> dict[str, Any]:
        return self._call("console_messages", limit=limit)

    def storage(
        self,
        area: str = "local",
        action: str = "get",
        key: str | None = None,
        value: str | None = None,
    ) -> dict[str, Any]:
        return self._call("storage", area=area, action=action, key=key, value=value)

    def session_state(
        self, action: str = "export", state: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return self._call("session_state", action=action, state=state)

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
        return self._call(
            "transfer",
            action=action,
            transfer_id=transfer_id,
            name=name,
            size=size,
            mime_type=mime_type,
            data=data,
            offset=offset,
            url=url,
            action_id=action_id,
            generation=generation,
        )

    def download(self, url: str) -> dict[str, Any]:
        return self._call("download", url=url)

    def upload(
        self,
        action_id: str,
        name: str,
        data: str,
        mime_type: str = "application/octet-stream",
        generation: str | None = None,
    ) -> dict[str, Any]:
        return self._call(
            "upload",
            action_id=action_id,
            name=name,
            data=data,
            mime_type=mime_type,
            generation=generation,
        )

    def authorization(self, origin: str, value: str | None = None) -> dict[str, Any]:
        return self._call("authorization", origin=origin, value=value)

    def cookies(
        self,
        action: str = "get",
        name: str | None = None,
        value: str | None = None,
    ) -> dict[str, Any]:
        return self._call("cookies", action=action, name=name, value=value)

    def new_tab(self, url: str) -> dict[str, Any]:
        return self._call("new_tab", url)

    def switch_tab(self, tab_id: str) -> dict[str, Any]:
        return self._call("switch_tab", tab_id)

    def close_tab(self, tab_id: str) -> dict[str, Any]:
        return self._call("close_tab", tab_id)

    def back(self) -> dict[str, Any]:
        return self._call("back")

    def forward(self) -> dict[str, Any]:
        return self._call("forward")

    def reload(self) -> dict[str, Any]:
        return self._call("reload")

    def capabilities(self) -> dict[str, Any]:
        return self._call("capabilities")

    def check(
        self, action_id: str, checked: bool, generation: str | None = None
    ) -> dict[str, Any]:
        return self.perform("check", action_id, checked, generation)

    def press(
        self, action_id: str, key: str, generation: str | None = None
    ) -> dict[str, Any]:
        return self.perform("press", action_id, key, generation)

    def metrics_snapshot(self) -> dict[str, Any]:
        """Operator-only local telemetry; no browser secrets or per-session labels."""
        with self._lock:
            self._telemetry.sample_memory(
                [self._worker.pid] if not self._closed else []
            )
            return self._telemetry.snapshot(int(not self._closed))

    def metrics_prometheus(self) -> str:
        with self._lock:
            return self._telemetry.prometheus(int(not self._closed))

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._worker.terminate()
            finally:
                self._pool.close()
                self.current_url, self.active_engine, self.tab_id = None, None, None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
