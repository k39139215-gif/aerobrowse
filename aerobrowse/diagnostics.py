"""Bounded, value-only diagnostics for one browser page."""

from collections import OrderedDict, deque
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from weakref import ReferenceType, ref

from aerobrowse.errors import AeroError

CAPACITY = 256
TEXT_LIMIT = 2048


def validate_limit(limit: int) -> None:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise AeroError(
            "INVALID_ARGUMENT", "Diagnostic limit must be an integer from 1 to 100"
        )


def _safe_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            return "[redacted]"
        return urlunsplit(
            (parts.scheme, parts.netloc.rsplit("@", 1)[-1], parts.path, "", "")
        )[:TEXT_LIMIT]
    except ValueError:
        return "[redacted]"


class PageDiagnostics:
    def __init__(self, page: Any):
        self.page = page
        self._requests: OrderedDict[ReferenceType[Any], dict[str, Any]] = OrderedDict()
        self._messages: deque[dict[str, str]] = deque(maxlen=CAPACITY)
        self._requests_dropped = 0
        self._messages_dropped = 0
        self._navigation_pending = False
        page.on("request", self._request)
        page.on("response", self._response)
        page.on("requestfinished", self._finished)
        page.on("requestfailed", self._failed)
        page.on("console", self._console)
        page.on("pageerror", self._page_error)

    def _reset(self) -> None:
        self._requests.clear()
        self._messages.clear()
        self._requests_dropped = 0
        self._messages_dropped = 0

    def _request(self, request: Any) -> None:
        if (
            request.is_navigation_request()
            and request.frame == self.page.main_frame
            and request.redirected_from is None
        ):
            self._reset()
            self._navigation_pending = True
        if len(self._requests) == CAPACITY:
            self._requests.popitem(last=False)
            self._requests_dropped += 1
        self._requests[ref(request)] = {
            "method": request.method,
            "url": _safe_url(request.url),
            "resource_type": request.resource_type,
            "status": None,
            "outcome": "pending",
        }

    def _response(self, response: Any) -> None:
        record = self._requests.get(ref(response.request))
        if record is not None:
            record["status"] = response.status

    def _finished(self, request: Any) -> None:
        record = self._requests.get(ref(request))
        if record is not None:
            record["outcome"] = "complete"

    def _failed(self, request: Any) -> None:
        record = self._requests.get(ref(request))
        if record is not None:
            record["outcome"] = "failed"
        if request.is_navigation_request() and request.frame == self.page.main_frame:
            self._navigation_pending = False

    def frame_navigated(self, event: dict[str, Any]) -> None:
        if event.get("frame", {}).get("parentId"):
            return
        if not self._navigation_pending:
            # BFCache restores commit a document without issuing a request.
            self._reset()
        self._navigation_pending = False

    def _message(self, kind: str, message: str) -> None:
        if len(self._messages) == CAPACITY:
            self._messages_dropped += 1
        self._messages.append({"type": kind, "message": message[:TEXT_LIMIT]})

    def _console(self, message: Any) -> None:
        self._message(message.type, message.text)

    def _page_error(self, error: Any) -> None:
        self._message("error", str(error))

    def network_requests(self, limit: int) -> dict[str, Any]:
        return {
            "success": True,
            "requests": [
                dict(record) for record in list(self._requests.values())[-limit:]
            ],
            "dropped": self._requests_dropped,
            "truncated": self._requests_dropped > 0 or len(self._requests) > limit,
        }

    def console_messages(self, limit: int) -> dict[str, Any]:
        return {
            "success": True,
            "messages": [dict(record) for record in list(self._messages)[-limit:]],
            "dropped": self._messages_dropped,
            "truncated": self._messages_dropped > 0 or len(self._messages) > limit,
        }
