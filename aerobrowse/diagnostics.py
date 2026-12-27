"""Bounded, value-only diagnostics for one browser page."""

from collections import OrderedDict, deque
from typing import Any
from urllib.parse import urlsplit, urlunsplit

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
    def __init__(self, page: Any, session: Any):
        self.page = page
        self._requests: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._messages: deque[dict[str, str]] = deque(maxlen=CAPACITY)
        self._requests_dropped = 0
        self._messages_dropped = 0
        self._navigation_pending = False
        self._navigation_request: str | None = None
        self._main_frame = session.send("Page.getFrameTree")["frameTree"]["frame"]["id"]
        session.on("Network.requestWillBeSent", self._request)
        session.on("Network.responseReceived", self._response)
        session.on("Network.loadingFinished", self._finished)
        session.on("Network.loadingFailed", self._failed)
        page.on("console", self._console)
        page.on("pageerror", self._page_error)

    def _reset(self) -> None:
        self._requests.clear()
        self._messages.clear()
        self._requests_dropped = 0
        self._messages_dropped = 0
        self._navigation_request = None

    def _request(self, event: dict[str, Any]) -> None:
        if (
            event.get("type") == "Document"
            and event.get("frameId") == self._main_frame
            and "redirectResponse" not in event
        ):
            self._reset()
            self._navigation_pending = True
            self._navigation_request = event["requestId"]
        identifier = event["requestId"]
        if identifier not in self._requests and len(self._requests) == CAPACITY:
            self._requests.popitem(last=False)
            self._requests_dropped += 1
        request = event["request"]
        self._requests[identifier] = {
            "method": request["method"],
            "url": _safe_url(request["url"]),
            "resource_type": event.get("type", "other").lower(),
            "status": None,
            "outcome": "pending",
        }

    def _response(self, event: dict[str, Any]) -> None:
        record = self._requests.get(event["requestId"])
        if record is not None:
            record["status"] = event["response"]["status"]

    def _finished(self, event: dict[str, Any]) -> None:
        record = self._requests.get(event["requestId"])
        if record is not None:
            record["outcome"] = "complete"

    def _failed(self, event: dict[str, Any]) -> None:
        record = self._requests.get(event["requestId"])
        if record is not None:
            record["outcome"] = "failed"
            if event["requestId"] == self._navigation_request:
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
