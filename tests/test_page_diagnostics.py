import gc
from types import SimpleNamespace

import pytest
from playwright.sync_api import Error as PlaywrightError

from aerobrowse.diagnostics import PageDiagnostics
from aerobrowse.fidelity import FidelityEngine


class Request(dict):
    def __init__(self, index=0, *, navigation=False, frame=None):
        super().__init__(
            requestId=str(index),
            frameId=frame,
            type="Document" if navigation else "Fetch",
            request={
                "method": "GET",
                "url": f"https://user:password@example.test/path/{index}?token=secret#private",
            },
        )


class Page:
    def __init__(self):
        self.handlers = {}
        self.main_frame = "main"

    def on(self, event, callback):
        self.handlers[event] = callback

    def is_closed(self):
        return False

    def send(self, method):
        assert method == "Page.getFrameTree"
        return {"frameTree": {"frame": {"id": self.main_frame}}}

    def emit(self, event, value):
        self.handlers[event](value)


def test_network_lifecycle_redaction_and_detached_results():
    page = Page()
    diagnostics = PageDiagnostics(page, page)
    request = Request()
    page.emit("Network.requestWillBeSent", request)
    assert diagnostics.network_requests(50)["requests"] == [
        {
            "method": "GET",
            "url": "https://example.test/path/0",
            "resource_type": "fetch",
            "status": None,
            "outcome": "pending",
        }
    ]
    page.emit(
        "Network.responseReceived", {"requestId": "0", "response": {"status": 503}}
    )
    assert diagnostics.network_requests(50)["requests"][0]["outcome"] == "pending"
    page.emit("Network.loadingFinished", request)
    result = diagnostics.network_requests(50)
    assert result["requests"][0]["status"] == 503
    assert result["requests"][0]["outcome"] == "complete"
    result["requests"][0]["status"] = 1
    assert diagnostics.network_requests(50)["requests"][0]["status"] == 503
    failed = Request(1)
    page.emit("Network.requestWillBeSent", failed)
    page.emit("Network.loadingFailed", failed)
    assert diagnostics.network_requests(1)["requests"][0]["outcome"] == "failed"
    assert diagnostics.network_requests(1)["truncated"]


def test_buffers_are_bounded_and_do_not_retain_browser_objects():
    import weakref

    page = Page()
    diagnostics = PageDiagnostics(page, page)
    first = Request()
    first_ref = weakref.ref(first)
    page.emit("Network.requestWillBeSent", first)
    del first
    gc.collect()
    assert first_ref() is None
    for index in range(1, 301):
        page.emit("Network.requestWillBeSent", Request(index))
        page.emit("console", SimpleNamespace(type="warning", text="x" * 3000))
    network = diagnostics.network_requests(100)
    console = diagnostics.console_messages(100)
    assert len(network["requests"]) == len(console["messages"]) == 100
    assert network["dropped"] == 45
    assert console["dropped"] == 44
    assert len(diagnostics._requests) == len(diagnostics._messages) == 256
    assert console["messages"][-1] == {"type": "warning", "message": "x" * 2048}
    assert network["requests"][-1]["url"].endswith("/300")


def test_long_urls_and_page_errors_are_bounded():
    page = Page()
    diagnostics = PageDiagnostics(page, page)
    request = Request()
    request["request"]["url"] = "https://example.test/" + "x" * 3000 + "?private=secret"
    page.emit("Network.requestWillBeSent", request)
    page.emit("pageerror", ValueError("error" * 1000))
    assert len(diagnostics.network_requests(1)["requests"][0]["url"]) == 2048
    assert diagnostics.console_messages(1)["messages"] == [
        {"type": "error", "message": ("error" * 1000)[:2048]}
    ]


def test_document_navigation_resets_buffers_and_preserves_initial_logs():
    page = Page()
    diagnostics = PageDiagnostics(page, page)
    page.emit("console", SimpleNamespace(type="log", text="old page"))
    request = Request(navigation=True, frame=page.main_frame)
    page.emit("Network.requestWillBeSent", request)
    diagnostics.frame_navigated({"frame": {"id": "main", "loaderId": "new"}})
    page.emit("console", SimpleNamespace(type="error", text="new page"))
    assert diagnostics.console_messages(50)["messages"] == [
        {"type": "error", "message": "new page"}
    ]
    assert len(diagnostics.network_requests(50)["requests"]) == 1
    diagnostics.frame_navigated({"frame": {"id": "child", "parentId": "main"}})
    assert len(diagnostics.console_messages(50)["messages"]) == 1
    diagnostics.frame_navigated({"frame": {"id": "main", "loaderId": "restored"}})
    assert diagnostics.console_messages(50)["messages"] == []
    assert diagnostics.network_requests(50)["requests"] == []


def test_failed_iframe_does_not_reset_pending_main_navigation():
    page = Page()
    diagnostics = PageDiagnostics(page, page)
    page.emit("Network.requestWillBeSent", Request(navigation=True, frame="main"))
    child = Request(1, navigation=True, frame="child")
    page.emit("Network.requestWillBeSent", child)
    page.emit("Network.loadingFailed", child)
    diagnostics.frame_navigated({"frame": {"id": "main"}})
    assert len(diagnostics.network_requests(50)["requests"]) == 2


@pytest.mark.parametrize(
    "url",
    [
        "https://[invalid/secret?token=x",
        "data:text/plain,secret",
        "javascript:secret",
        "file:///private",
    ],
)
def test_unsupported_or_malformed_urls_do_not_expose_payloads(url):
    page = Page()
    diagnostics = PageDiagnostics(page, page)
    request = Request()
    request["request"]["url"] = url
    page.emit("Network.requestWillBeSent", request)
    assert diagnostics.network_requests(50)["requests"][0]["url"] == "[redacted]"


@pytest.mark.parametrize("operation", ["network_requests", "console_messages"])
@pytest.mark.parametrize("limit", [None, True, 0, 101, 1.5, "50"])
def test_invalid_limits_precede_browser_startup(operation, limit):
    engine = FidelityEngine()
    result = getattr(engine, operation)(limit)
    assert result["error"]["code"] == "INVALID_ARGUMENT"
    assert engine.browser is None


@pytest.mark.parametrize("operation", ["network_requests", "console_messages"])
def test_empty_session_inspection_does_not_start_browser(operation):
    engine = FidelityEngine()
    assert getattr(engine, operation)()["error"]["code"] == "NO_ACTIVE_PAGE"
    assert engine.browser is None


def test_inspection_drains_events_without_invalidating_actions_or_other_tabs():
    engine = FidelityEngine()
    page = Page()
    other = Page()
    engine.current_page = page
    engine.generation = "keep-generation"
    context = object()
    engine._action_context = context
    engine._diagnostics = {
        page: PageDiagnostics(page, page),
        other: PageDiagnostics(other, other),
    }
    other.emit("console", SimpleNamespace(type="error", text="background tab"))
    calls = []

    def send(method):
        calls.append(method)
        page.emit("console", SimpleNamespace(type="log", text="drained"))

    engine._brokers[page] = SimpleNamespace(send=send)
    assert engine.console_messages()["messages"] == [
        {"type": "log", "message": "drained"}
    ]
    assert calls == ["Page.getFrameTree"]
    assert engine.generation == "keep-generation"
    assert engine._action_context is context
    assert engine._diagnostics[other].console_messages(50)["messages"] == [
        {"type": "error", "message": "background tab"}
    ]
    engine._tab_closed("tab", other)
    assert other not in engine._diagnostics


def test_inspection_handles_closed_protocol_connection():
    engine = FidelityEngine()
    page = Page()
    engine.current_page = page
    engine._diagnostics[page] = PageDiagnostics(page, page)

    def send(method):
        raise PlaywrightError("closed")

    engine._brokers[page] = SimpleNamespace(send=send)
    assert engine.network_requests()["error"]["code"] == "DIAGNOSTICS_FAILED"
