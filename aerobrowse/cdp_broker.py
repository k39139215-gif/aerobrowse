"""CDP Fetch adapter: intercept every redirect hop rather than Playwright route chains."""

import base64
import binascii
import inspect
from typing import Any

from playwright.async_api import CDPSession as AsyncCDPSession
from playwright.sync_api import Error as PlaywrightError

from aerobrowse.errors import AeroError

FAIL_REQUEST = "Fetch.failRequest"
MAX_BODY_ENTRIES = 4096


class Request:
    def __init__(
        self,
        session: Any,
        event: dict[str, Any],
        *,
        page: Any,
        main_frame_id: str,
        redirect_count: int,
        max_body_bytes: int,
    ):
        self.session, self.event = session, event
        self.page = page
        request = event["request"]
        self.url = request["url"]
        self.method = request["method"]
        self.resource_type = event.get("resourceType", "Other").lower()
        self.is_main_frame = (
            event.get("frameId") == main_frame_id
            and event.get("resourceType", "").lower() == "document"
        )
        self.redirect_count = redirect_count
        self.network_id = event.get("networkId")
        self._headers = request.get("headers", {})
        self.post_data_buffer = b""
        if request.get("postDataEntries"):
            entries = request["postDataEntries"]
            if not isinstance(entries, list):
                raise AeroError("INVALID_REQUEST", "Browser request body is malformed")
            if len(entries) > min(max_body_bytes, MAX_BODY_ENTRIES):
                raise AeroError("REQUEST_TOO_LARGE", "Request body exceeds limit")
            max_encoded_bytes = ((max_body_bytes + 2) // 3) * 4
            chunks = []
            total = 0
            for entry in entries:
                encoded = entry.get("bytes") if isinstance(entry, dict) else None
                if not isinstance(encoded, str):
                    raise AeroError(
                        "INVALID_REQUEST", "Browser request body is malformed"
                    )
                if len(encoded) > max_encoded_bytes:
                    raise AeroError("REQUEST_TOO_LARGE", "Request body exceeds limit")
                try:
                    chunk = base64.b64decode(encoded, validate=True)
                except (ValueError, binascii.Error) as exc:
                    raise AeroError(
                        "INVALID_REQUEST", "Browser request body is malformed"
                    ) from exc
                total += len(chunk)
                if total > max_body_bytes:
                    raise AeroError("REQUEST_TOO_LARGE", "Request body exceeds limit")
                chunks.append(chunk)
            self.post_data_buffer = b"".join(chunks)
        elif "postData" in request:
            post_data = request["postData"]
            if not isinstance(post_data, str):
                raise AeroError("INVALID_REQUEST", "Browser request body is malformed")
            if len(post_data) > max_body_bytes:
                raise AeroError("REQUEST_TOO_LARGE", "Request body exceeds limit")
            self.post_data_buffer = post_data.encode("utf-8")
            if len(self.post_data_buffer) > max_body_bytes:
                raise AeroError("REQUEST_TOO_LARGE", "Request body exceeds limit")
        elif request.get("hasPostData"):
            # Never silently send an empty or truncated upload.
            raise AeroError(
                "UNSUPPORTED_CAPABILITY",
                "Request body is unavailable for safe brokering",
            )

    def all_headers(self) -> dict[str, str]:
        return dict(self._headers)


class Route:
    def __init__(
        self,
        session: Any,
        event: dict[str, Any],
        *,
        page: Any,
        main_frame_id: str,
        redirect_count: int,
        max_body_bytes: int,
    ):
        self.session, self.request_id = session, event["requestId"]
        self.async_session = AsyncCDPSession(session._impl_obj)
        self.request = Request(
            session,
            event,
            page=page,
            main_frame_id=main_frame_id,
            redirect_count=redirect_count,
            max_body_bytes=max_body_bytes,
        )

    def abort(self, _reason: str) -> None:
        self.session.send(
            FAIL_REQUEST,
            {"requestId": self.request_id, "errorReason": "BlockedByClient"},
        )

    def fulfill(self, *, status: int, headers: dict[str, str], body: bytes) -> None:
        fields = []
        for name, value in headers.items():
            for part in value.split("\n") if name.lower() == "set-cookie" else [value]:
                fields.append({"name": name, "value": part})
        self.session.send(
            "Fetch.fulfillRequest",
            {
                "requestId": self.request_id,
                "responseCode": status,
                "responseHeaders": fields,
                "body": base64.b64encode(body).decode("ascii"),
            },
        )

    async def abort_async(self) -> None:
        await self.async_session.send(
            FAIL_REQUEST,
            {"requestId": self.request_id, "errorReason": "BlockedByClient"},
        )

    async def fulfill_async(
        self, *, status: int, headers: dict[str, str], body: bytes
    ) -> None:
        fields = [
            {"name": name, "value": part}
            for name, value in headers.items()
            for part in (value.split("\n") if name.lower() == "set-cookie" else [value])
        ]
        await self.async_session.send(
            "Fetch.fulfillRequest",
            {
                "requestId": self.request_id,
                "responseCode": status,
                "responseHeaders": fields,
                "body": base64.b64encode(body).decode("ascii"),
            },
        )


def install(page: Any, broker: Any, failed: Any, *, max_body_bytes: int) -> Any:
    session = page.context.new_cdp_session(page)
    async_session = AsyncCDPSession(session._impl_obj)
    main_frame_id = session.send("Page.getFrameTree")["frameTree"]["frame"]["id"]
    redirect_counts: dict[str, int] = {}

    def request_will_be_sent(event: dict[str, Any]) -> None:
        request_id = event["requestId"]
        if event.get("redirectResponse"):
            redirect_counts[request_id] = redirect_counts.get(request_id, 0) + 1

    def request_finished(event: dict[str, Any]) -> None:
        redirect_counts.pop(event["requestId"], None)

    session.on("Network.requestWillBeSent", request_will_be_sent)
    session.on("Network.loadingFinished", request_finished)
    session.on("Network.loadingFailed", request_finished)
    session.send("Network.enable")

    async def paused(event: dict[str, Any]) -> None:
        is_main_frame = (
            event.get("frameId") == main_frame_id
            and event.get("resourceType", "").lower() == "document"
        )
        try:
            network_id = event.get("networkId")
            redirects = (
                redirect_counts.get(network_id, 0) if isinstance(network_id, str) else 0
            )
            result = broker(
                Route(
                    session,
                    event,
                    page=page,
                    main_frame_id=main_frame_id,
                    redirect_count=redirects,
                    max_body_bytes=max_body_bytes,
                )
            )
            if inspect.isawaitable(result):
                await result
        except AeroError as exc:
            failed(page, exc, is_main_frame)
            await async_session.send(
                FAIL_REQUEST,
                {"requestId": event["requestId"], "errorReason": "BlockedByClient"},
            )
        except (ValueError, KeyError, TypeError):
            failed(
                page,
                AeroError(
                    "INVALID_REQUEST", "Browser request cannot be safely decoded"
                ),
                is_main_frame,
            )
            await async_session.send(
                FAIL_REQUEST,
                {"requestId": event["requestId"], "errorReason": "BlockedByClient"},
            )
        except PlaywrightError:
            failed(
                page,
                AeroError(
                    "BROWSER_ROUTE_CLOSED", "Browser request closed during interception"
                ),
                is_main_frame,
            )

    session.on("Fetch.requestPaused", paused)
    session.send(
        "Fetch.enable",
        {
            "patterns": [{"urlPattern": "*", "requestStage": "Request"}],
            "handleAuthRequests": False,
        },
    )
    return session
