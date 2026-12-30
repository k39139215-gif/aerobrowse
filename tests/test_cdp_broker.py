"""Bounded decoding for intercepted Chromium request bodies."""

from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock

import pytest
from playwright.sync_api import Error as PlaywrightError

from aerobrowse.cdp_broker import Request
from aerobrowse.errors import AeroError
from aerobrowse.fidelity import FidelityEngine, _redirect_count


def request_for(*, entries=None, post_data=None, max_body_bytes=4):
    payload = {"url": "https://example.com/", "method": "POST"}
    if entries is not None:
        payload["postDataEntries"] = entries
    if post_data is not None:
        payload["postData"] = post_data
    return Request(
        object(),
        {
            "request": payload,
            "frameId": "main",
            "resourceType": "Document",
            "networkId": "network-1",
        },
        page=object(),
        main_frame_id="main",
        redirect_count=0,
        max_body_bytes=max_body_bytes,
    )


def test_request_body_entry_fragments_are_bounded_after_decoding():
    assert (
        request_for(entries=[{"bytes": "YQ=="}, {"bytes": "Yg=="}]).post_data_buffer
        == b"ab"
    )
    with pytest.raises(AeroError, match="Request body exceeds limit") as error:
        request_for(
            entries=[
                {"bytes": "YQ=="},
                {"bytes": "Yg=="},
                {"bytes": "Yw=="},
                {"bytes": "ZA=="},
                {"bytes": "ZQ=="},
            ]
        )
    assert error.value.code == "REQUEST_TOO_LARGE"


def test_request_body_rejects_oversized_encoded_and_malformed_entries():
    with pytest.raises(AeroError) as too_large:
        request_for(entries=[{"bytes": "YWFhYWFhYWFhYWFh"}])
    assert too_large.value.code == "REQUEST_TOO_LARGE"

    with pytest.raises(AeroError) as malformed:
        request_for(entries=[{"bytes": "%%%%"}])
    assert malformed.value.code == "INVALID_REQUEST"

    too_many_fragments = [{"bytes": ""}] * 5
    with pytest.raises(AeroError) as fragmented:
        request_for(entries=too_many_fragments)
    assert fragmented.value.code == "REQUEST_TOO_LARGE"


def test_request_body_rejects_non_text_post_data():
    payload = {
        "url": "https://example.com/",
        "method": "POST",
        "postData": 123,
    }
    with pytest.raises(AeroError) as malformed:
        Request(
            object(),
            {
                "request": payload,
                "frameId": "main",
                "resourceType": "Document",
                "networkId": "network-1",
            },
            page=object(),
            main_frame_id="main",
            redirect_count=0,
            max_body_bytes=4,
        )
    assert malformed.value.code == "INVALID_REQUEST"


@pytest.mark.parametrize("post_data", ["12345", "ééé"])
def test_text_request_body_limit_uses_encoded_bytes(post_data):
    with pytest.raises(AeroError) as error:
        request_for(post_data=post_data)
    assert error.value.code == "REQUEST_TOO_LARGE"


def test_redirect_count_supports_playwright_redirected_from_chain():
    first = SimpleNamespace(redirected_from=None)
    second = SimpleNamespace(redirected_from=first)
    latest = SimpleNamespace(redirected_from=second)
    assert _redirect_count(latest, limit=5) == 2


def test_redirect_count_stops_at_limit_for_long_playwright_chain():
    request = SimpleNamespace(redirected_from=None)
    for _ in range(50):
        request = SimpleNamespace(redirected_from=request)
    assert _redirect_count(request, limit=3) == 4


def test_redirect_count_preserves_broker_adapter_counter():
    request = SimpleNamespace(redirect_count=2, redirected_from=object())
    assert _redirect_count(request, limit=5) == 2


@pytest.mark.parametrize("frame_kind", ["main", "child", "unavailable", "image"])
def test_sync_route_attributes_document_failures_only_to_the_owning_frame(frame_kind):
    engine = FidelityEngine()
    page = Mock()
    engine._frame_errors[page] = None
    request = Mock(
        spec=[
            "url",
            "method",
            "resource_type",
            "all_headers",
            "post_data_buffer",
            "frame",
        ],
        url="https://example.com/",
        method="GET",
        resource_type="image" if frame_kind == "image" else "document",
        all_headers=dict,
        post_data_buffer=None,
    )
    if frame_kind in {"unavailable", "image"}:
        unavailable = PropertyMock(side_effect=PlaywrightError("No frame yet"))
        type(request).frame = unavailable
    else:
        request.frame = SimpleNamespace(page=page)
        if frame_kind == "main":
            page.main_frame = request.frame
    route = Mock(spec=["request", "fulfill", "abort"], request=request)
    denied = AeroError("BLOCKED_URL", "Denied by policy")
    engine.transport = Mock()
    engine.transport._browser_request.side_effect = denied
    engine._broker(route)
    route.abort.assert_called_once_with("blockedbyclient")
    route.fulfill.assert_not_called()
    if frame_kind == "image":
        unavailable.assert_not_called()
    assert engine._network_errors == ({page: denied} if frame_kind == "main" else {})
    assert engine._frame_errors[page] is (denied if frame_kind == "child" else None)


def test_sync_route_checks_closed_shadow_on_the_supervised_main_frame():
    engine = FidelityEngine()
    page = Mock()
    engine._frame_errors[page] = None
    page.main_frame = SimpleNamespace(page=page)
    request = SimpleNamespace(resource_type="document", frame=page.main_frame)
    response = SimpleNamespace(
        status=200,
        headers={},
        body=b'<div><template shadowrootmode="closed">detail</template></div>',
    )
    with pytest.raises(AeroError) as rejected:
        engine._check_document(request, response)
    assert rejected.value.code == "UNRESOLVED_SHADOW"
    request.frame = SimpleNamespace(page=page)
    engine._check_document(request, response)
    early = Mock(resource_type="document")
    type(early).frame = PropertyMock(side_effect=PlaywrightError("No frame yet"))
    with pytest.raises(AeroError) as unresolved:
        engine._check_document(early, response)
    assert unresolved.value.code == "UNRESOLVED_SHADOW"
