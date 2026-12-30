"""Hybrid page state. Static action candidates never execute against a different DOM."""

from __future__ import annotations

import uuid
from threading import RLock
from typing import TYPE_CHECKING, Any, Self

from aerobrowse.errors import AeroError

if TYPE_CHECKING:
    from aerobrowse.fidelity import FidelityEngine
    from aerobrowse.security import NetworkPolicy
    from aerobrowse.turbo import TurboEngine


def defer_output_measurement():
    from aerobrowse.tokens import defer_output_measurement as implementation

    return implementation()


def measure_output(result: dict[str, Any]) -> dict[str, Any]:
    from aerobrowse.tokens import measure_output as implementation

    return implementation(result)


def prewarm() -> None:
    from aerobrowse.tokens import prewarm as implementation

    implementation()


def _fallback_reason(result: dict[str, Any]) -> str | None:
    if not result.get("success"):
        return None
    if result.get("needs_fidelity"):
        return "dynamic_content"
    reasons = result.get("static_incomplete_reasons", ())
    if "iframe" in reasons:
        return "iframe"
    if "declarative_shadow" in reasons:
        return "declarative_shadow"
    if "pending_content" in reasons:
        return "pending_content"
    # A JS notice alone can be documentation. Repeated unlabelled links
    # pointing back at the document are additional evidence of placeholders.
    actions = result.get("actions", ())
    if len(actions) >= 2 and "enable javascript" in result.get("markdown", "").lower():
        url = str(result.get("url", "")).split("?", 1)[0].split("#", 1)[0]
        if (
            sum(
                a.get("tag") == "a" and not a.get("label") and a.get("href") == url
                for a in actions
            )
            >= 2
        ):
            return "pending_content"
    return None


class AeroBrowser:
    def __init__(
        self,
        default_mode: str = "auto",
        *,
        policy: NetworkPolicy | None = None,
        fidelity_allowed: bool = True,
    ):
        if default_mode not in {"auto", "turbo", "fidelity"}:
            raise ValueError("default_mode must be auto, turbo or fidelity")
        self.default_mode = default_mode
        self._fidelity_allowed = fidelity_allowed
        self._policy: NetworkPolicy | None = policy
        self._turbo: TurboEngine | None = None
        self._fidelity: FidelityEngine | None = None
        self.current_url: str | None = None
        self.active_engine: str | None = None
        self.session_id = uuid.uuid4().hex
        self._snapshot: dict[str, Any] | None = None
        self._lock = RLock()

    @property
    def policy(self) -> NetworkPolicy:
        if self._policy is None:
            from aerobrowse.security import NetworkPolicy

            self._policy = NetworkPolicy()
        return self._policy

    @policy.setter
    def policy(self, value: NetworkPolicy | None) -> None:
        self._policy = value

    @property
    def turbo(self) -> TurboEngine:
        if self._turbo is None:
            from aerobrowse.turbo import TurboEngine

            self._turbo = TurboEngine(policy=self.policy)
        return self._turbo

    def _get_fidelity(self) -> FidelityEngine:
        if not self._fidelity_allowed:
            raise AeroError(
                "RESOURCE_ISOLATION_UNAVAILABLE",
                "Fidelity requires enforced aggregate quotas",
            )
        if self._fidelity is None:
            from aerobrowse.fidelity import FidelityEngine

            self._fidelity = FidelityEngine(policy=self.policy)
        return self._fidelity

    def _remember(self, result: dict[str, Any]) -> dict[str, Any]:
        result["session_id"] = self.session_id
        if not result.get("success") and self._fidelity is not None:
            result.setdefault("tab_id", self._fidelity._active_tab_id())
            result.setdefault("url", self.current_url)
            result.setdefault("generation", self._fidelity.generation or None)
            result["recovery"] = self.capabilities()["recovery"].get(
                result.get("error", {}).get("code"),
                "Inspect capabilities or navigate to an owned page",
            )
        if result.get("error", {}).get("code") == "TOKENIZER_ERROR":
            return result
        try:
            result.update(measure_output(result))
        except AeroError as exc:
            if exc.code != "TOKENIZER_ERROR":
                raise
            return {**exc.result(), "session_id": self.session_id}
        if result.get("success"):
            self.current_url = result["url"]
            self.active_engine = result["engine"]
            self._snapshot = result
        return result

    def fetch(
        self,
        url: str,
        force_fidelity: bool = False,
        *,
        capture_viewport: tuple[int, int] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            # Start exact tokenizer initialization before importing the static
            # transport and parser. The daemon work overlaps network startup.
            prewarm()
            # Failed navigation invalidates previous state rather than exposing it as current.
            self.current_url, self.active_engine, self._snapshot = None, None, None
            live = (
                force_fidelity
                or self.default_mode == "fidelity"
                or (self._fidelity is not None and self._fidelity.tabs()["tabs"])
            )
            # Only the final envelope contains the session and fallback fields.
            with defer_output_measurement():
                if live:
                    # Keep cookies and history in the active tab after escalation.
                    fidelity = self._get_fidelity()
                    result = (
                        fidelity.navigate(url, viewport=capture_viewport)
                        if capture_viewport is not None
                        else fidelity.navigate(url)
                    )
                else:
                    result = self.turbo.fetch(url)
                    if self.default_mode == "auto" and (
                        reason := _fallback_reason(result)
                    ):
                        result = self._get_fidelity().navigate(result["url"])
                        result["fallback_reason"] = reason
            return self._remember(result)

    def _interactive(self) -> dict[str, Any] | None:
        if not self.current_url:
            return AeroError(
                "NO_ACTIVE_PAGE", "Navigate before performing actions"
            ).result()
        if self.active_engine != "fidelity":
            result = self._remember(self._get_fidelity().navigate(self.current_url))
            if result.get("success"):
                # Deliberate resnapshot handshake: callers must select a live action.
                result = dict(result)
                result.update(
                    success=False,
                    error={
                        "code": "STALE_ACTION_ID",
                        "message": "Page synchronized to Chromium; use the returned live action IDs",
                    },
                    synchronized=True,
                )
            return result
        return None

    def perform(
        self,
        operation: str,
        action_id: str,
        value: Any = None,
        generation: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            synchronization = self._interactive()
            if synchronization is not None:
                return synchronization
            return self._remember(
                self._get_fidelity().perform(operation, action_id, value, generation)
            )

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

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            if self.active_engine == "turbo" and self._snapshot:
                return dict(self._snapshot)
            if self.active_engine == "fidelity":
                return self._remember(self._get_fidelity().snapshot())
            return AeroError(
                "NO_ACTIVE_PAGE", "Navigate before requesting a snapshot"
            ).result()

    def scroll(self, x: int = 0, y: int = 600) -> dict[str, Any]:
        with self._lock:
            sync = self._interactive()
            return (
                sync
                if sync is not None
                else self._remember(self._get_fidelity().scroll(x, y))
            )

    def wait(
        self,
        action_id: str | None = None,
        generation: str | None = None,
        timeout_ms: int = 5000,
        *,
        name: str | None = None,
        role: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            sync = self._interactive()
            return (
                sync
                if sync is not None
                else self._remember(
                    self._get_fidelity().wait(
                        action_id, generation, timeout_ms, name=name, role=role
                    )
                )
            )

    def screenshot(
        self, *, full_page: bool = False, viewport: tuple[int, int] | None = None
    ) -> bytes:
        with self._lock:
            sync = self._interactive()
            if sync is not None:
                error = sync.get("error", {})
                raise AeroError(
                    error.get("code", "STALE_ACTION_ID"),
                    error.get("message", "Refresh snapshot"),
                )
            return self._get_fidelity().screenshot(
                full_page=full_page, viewport=viewport
            )

    def tabs(self) -> dict[str, Any]:
        with self._lock:
            return {**self._get_fidelity().tabs(), "session_id": self.session_id}

    def _page_operation(self, operation: str, **kwargs: Any) -> Any:
        from playwright.sync_api import Error as PlaywrightError

        with self._lock:
            if not self.current_url:
                return AeroError(
                    "NO_ACTIVE_PAGE", "Navigate before using page tools"
                ).result()
            fidelity = self._get_fidelity()
            if self.active_engine != "fidelity":
                result = self._remember(fidelity.navigate(self.current_url))
                if not result.get("success"):
                    return result
            try:
                return getattr(fidelity, operation)(**kwargs)
            except AeroError as exc:
                return exc.result()
            except PlaywrightError:
                return AeroError(
                    "BROWSER_OPERATION_FAILED", "Page operation failed"
                ).result()
            finally:
                self._snapshot = None

    def pdf(self, landscape: bool = False) -> bytes:
        result = self._page_operation("pdf", landscape=landscape)
        if isinstance(result, dict):
            error = result["error"]
            raise AeroError(error["code"], error["message"])
        return result

    def evaluate(self, expression: str, timeout_ms: int = 1000) -> dict[str, Any]:
        return self._page_operation(
            "evaluate", expression=expression, timeout_ms=timeout_ms
        )

    def _diagnostics(self, operation: str, limit: int) -> dict[str, Any]:
        with self._lock:
            if type(limit) is not int or not 1 <= limit <= 100:
                return AeroError(
                    "INVALID_ARGUMENT", "limit must be from 1 to 100"
                ).result()
            if not self.current_url:
                return AeroError(
                    "NO_ACTIVE_PAGE", "Navigate before inspecting diagnostics"
                ).result()
            if self.active_engine != "fidelity" or self._fidelity is None:
                return AeroError(
                    "FIDELITY_REQUIRED",
                    "Navigate with force_fidelity=True to capture page diagnostics",
                ).result()
            try:
                return getattr(self._fidelity, operation)(limit=limit)
            except AeroError as exc:
                return exc.result()

    def network_requests(self, limit: int = 50) -> dict[str, Any]:
        return self._diagnostics("network_requests", limit)

    def console_messages(self, limit: int = 50) -> dict[str, Any]:
        return self._diagnostics("console_messages", limit)

    def storage(
        self,
        area: str = "local",
        action: str = "get",
        key: str | None = None,
        value: str | None = None,
    ) -> dict[str, Any]:
        return self._page_operation(
            "storage", area=area, action=action, key=key, value=value
        )

    def session_state(
        self, action: str = "export", state: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return self._page_operation("session_state", action=action, state=state)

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
        return self._page_operation(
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
        return self._page_operation("download", url=url)

    def upload(
        self,
        action_id: str,
        name: str,
        data: str,
        mime_type: str = "application/octet-stream",
        generation: str | None = None,
    ) -> dict[str, Any]:
        return self._page_operation(
            "upload",
            action_id=action_id,
            name=name,
            data=data,
            mime_type=mime_type,
            generation=generation,
        )

    def authorization(self, origin: str, value: str | None = None) -> dict[str, Any]:
        return self._page_operation("authorization", origin=origin, value=value)

    def cookies(
        self,
        action: str = "get",
        name: str | None = None,
        value: str | None = None,
    ) -> dict[str, Any]:
        return self._page_operation("cookies", action=action, name=name, value=value)

    def new_tab(self, url: str) -> dict[str, Any]:
        with self._lock:
            fidelity = self._get_fidelity()
            try:
                self.policy.validate(url)
            except AeroError as exc:
                return exc.result()
            if len(fidelity.tabs()["tabs"]) >= fidelity.max_tabs:
                return AeroError("TAB_LIMIT", "Maximum browser tabs reached").result()
            if self.active_engine == "turbo" and self.current_url:
                synchronized = fidelity.navigate(self.current_url)
                if not synchronized.get("success"):
                    return synchronized
                self._remember(synchronized)
            result = fidelity.new_tab(url)
            if not result.get("success") and fidelity.current_page is not None:
                # A failed tab navigation must never leave a previous snapshot
                # advertised as the current live document.
                self.current_url, self.active_engine, self._snapshot = None, None, None
            return self._remember(result)

    def switch_tab(self, tab_id: str) -> dict[str, Any]:
        with self._lock:
            return self._remember(self._get_fidelity().switch_tab(tab_id))

    def close_tab(self, tab_id: str) -> dict[str, Any]:
        with self._lock:
            result = self._get_fidelity().close_tab(tab_id)
            if result.get("success") and result.get("tab_id") is None:
                self.current_url, self.active_engine, self._snapshot = None, None, None
                return {**result, "session_id": self.session_id}
            return self._remember(result)

    def _history(self, direction: str) -> dict[str, Any]:
        with self._lock:
            if self.active_engine != "fidelity":
                return AeroError(
                    "NO_ACTIVE_PAGE", "History requires an active Chromium tab"
                ).result()
            result = getattr(self._get_fidelity(), direction)()
            if (
                not result.get("success")
                and result.get("error", {}).get("code") != "HISTORY_UNAVAILABLE"
            ):
                self.current_url, self.active_engine, self._snapshot = None, None, None
            return self._remember(result)

    def back(self) -> dict[str, Any]:
        return self._history("back")

    def forward(self) -> dict[str, Any]:
        return self._history("forward")

    def reload(self) -> dict[str, Any]:
        with self._lock:
            if self.active_engine == "turbo" and self.current_url:
                return self.fetch(self.current_url)
            if self._fidelity is None:
                return AeroError("NO_ACTIVE_PAGE", "Navigate before reloading").result()
            return self._remember(self._fidelity.reload())

    @staticmethod
    def capabilities() -> dict[str, Any]:
        from aerobrowse.views import MAX_ACTIONS, MAX_CHARS, MAX_TOKENS, MIN_TOKENS

        return {
            "success": True,
            "operations": [
                "navigate",
                "snapshot",
                "find_text",
                "capabilities",
                "click",
                "fill",
                "select",
                "check",
                "press",
                "scroll",
                "wait",
                "screenshot",
                "pdf",
                "evaluate",
                "storage",
                "cookies",
                "authorization",
                "session_state",
                "upload",
                "download",
                "transfer",
                "network_requests",
                "console_messages",
                "tabs",
                "new_tab",
                "switch_tab",
                "close_tab",
                "back",
                "forward",
                "reload",
                "close",
            ],
            "max_tabs": 8,
            "snapshot_views": {
                "max_tokens": [MIN_TOKENS, MAX_TOKENS],
                "max_actions": MAX_ACTIONS,
                "max_chars": MAX_CHARS,
                "cursor": "Continue the same capture with next_cursor and max_tokens",
                "since": "Compare against the last budgeted snapshot_id. Use only newly returned action IDs.",
            },
            "input_mode": "synthetic_dom",
            "wait_semantics": "Existing ID validates identity immediately; name/role waits for an enabled control and returns fresh IDs without execution",
            "keyboard_semantics": "Synthetic keydown/beforeinput/input/keyup; text editing and caret selection; Enter submits input form or inserts textarea newline; no trusted physical events",
            "keys": [
                "Enter",
                "Escape",
                "Backspace",
                "Delete",
                "Control+A",
                "Meta+A",
                "single printable Unicode character",
                "ArrowUp",
                "ArrowDown",
                "ArrowLeft",
                "ArrowRight",
                "Home",
                "End",
            ],
            "cookies": "ephemeral context-scoped; shared only within owning session",
            "authorization": "one explicit HTTP Authorization value per session, scoped to an exact origin; null clears it",
            "portable_data_limit_bytes": 2 * 1024 * 1024,
            "transfer_file_limit_bytes": 16 * 1024 * 1024,
            "transfer_chunk_limit_bytes": 256 * 1024,
            "session_state": "current-origin local/session storage and applicable host-only unpartitioned cookies; explicit sensitive JSON; import replaces storage and merges cookies",
            "upload": "one inline base64 file, fresh file-input action; no host paths",
            "download": "same-origin URL fetched by Chromium through broker; inline base64 result; disk downloads denied",
            "websockets": {
                "python": "Pinned top-document ws/wss relay, zero or one negotiated subprotocol, bounded messages and lifetime. Iframe and Worker sockets denied.",
                "native": "Same-origin document ws/wss relay, up to 16 offered protocols. Iframe and Worker sockets denied.",
            },
            "unsupported": [
                "trusted physical input",
                "host filesystem paths and unrestricted profile mounting",
                "HTTP authentication challenge negotiation",
            ],
            "recovery": {
                "STALE_SNAPSHOT": "Request a fresh budgeted snapshot without cursor or since",
                "TOKEN_BUDGET_TOO_SMALL": "Increase max_tokens or request a full snapshot",
                "STALE_ACTION_ID": "Request browser_snapshot and choose a new action; IDs are never remapped",
                "TAB_NOT_FOUND": "List owned tabs and select a returned tab ID",
                "TIMEOUT": "Worker and session are retired; create a new session and log in again",
                "PAGE_NAVIGATED": "Request browser_snapshot; navigate again if no active page",
            },
        }

    def close(self) -> None:
        with self._lock:
            if self._fidelity:
                self._fidelity.close()
                self._fidelity = None
            if self._turbo is not None:
                self._turbo.close()
            self.current_url, self.active_engine, self._snapshot = None, None, None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
