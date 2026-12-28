"""Public worker output must fit the actual JSON budget, including the envelope."""

import json

import pytest

from aerobrowse import AeroBrowser
from aerobrowse.security import NetworkPolicy
from aerobrowse.tokens import encoding
from benchmarks.compatibility.fixtures import fixture_servers

POLICY = NetworkPolicy(allow_networks=("127.0.0.1/32",))


def assert_budget(page, limit):
    assert page["success"], page
    assert page["content_trust"] == "untrusted_page_data"
    assert page["session_id"] and page["request_id"]
    payload = {k: v for k, v in page.items() if k != "serialized_output"}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    count = len(encoding("cl100k_base").encode(raw, disallowed_special=()))
    assert count == page["serialized_output"]["tokens"] <= limit
    assert len(raw.encode()) == page["serialized_output"]["bytes"]


def test_budgeted_fetch_reassembles_unicode_and_duplicate_actions():
    content = '👩🏾‍🔬 ن 中文 \n" <|endoftext|> ' * 120
    html = (
        '<title>Stock</title><main><div hidden>Secret</div><iframe src="/example"></iframe>'
        + content
        + "<button>Repeat</button>" * 18
        + '<input type="hidden" name="Secret"></main>'
    )
    with (
        fixture_servers({"/report": html}) as base,
        AeroBrowser("turbo", policy=POLICY) as browser,
    ):
        page = browser.fetch(base + "/report", max_tokens=512)
        assert_budget(page, 512)
        assert page["next_cursor"] and page["actions"]
        original = page["snapshot_id"]
        pages = [page]
        while cursor := page["next_cursor"]:
            assert len(pages) < 60
            page = browser.snapshot(max_tokens=512, cursor=cursor)
            assert_budget(page, 512)
            assert page["snapshot_id"] == original
            assert page["markdown"] or page["actions"]
            pages.append(page)
        assert "Secret" not in str(pages)
        assert all(p["static_incomplete_reasons"] == ["iframe"] for p in pages)
        assert len({p["request_id"] for p in pages}) == len(pages)
        replay = browser.snapshot(max_tokens=512, cursor=pages[0]["next_cursor"])
        assert replay["error"]["code"] == "STALE_SNAPSHOT"
        reference = browser.snapshot(compact=True)
        assert "".join(p["markdown"] for p in pages) == reference["markdown"]
        actions = [a for p in pages for a in p["actions"]]
        assert actions == reference["actions"] and len(actions) == 18
        assert not any(a["executable"] for a in actions)
        assert "next_cursor" not in reference


@pytest.fixture
def long_site():
    with fixture_servers(
        {"/form": "<button>Continue</button>" * 24, "/": "<p>Done</p>"}
    ) as origin:
        yield origin


def test_invalid_view_options_and_navigation_invalidation(long_site):
    with AeroBrowser("turbo", policy=POLICY) as browser:
        for options in [{"max_tokens": n} for n in (True, 511, 32769, 600.0, "600")] + [
            {"cursor": "a" * 32},
            {"max_tokens": 600, "since": ""},
            {"max_tokens": 600, "compact": True},
            {"max_tokens": 600, "cursor": "a" * 32, "since": "b" * 32},
        ]:
            assert browser.snapshot(**options)["error"]["code"] == "INVALID_ARGUMENT"
        assert browser.snapshot(max_tokens=512)["error"]["code"] == "NO_ACTIVE_PAGE"
        first = browser.fetch(long_site + "/form", max_tokens=512)
        assert_budget(first, 512)
        assert browser.fetch(long_site + "/")["success"]
        for field, key in (("since", "snapshot_id"), ("cursor", "next_cursor")):
            assert first[key]
            stale = browser.snapshot(max_tokens=512, **{field: first[key]})
            assert stale["error"]["code"] == "STALE_SNAPSHOT"
        assert browser.snapshot()["success"]


def test_budget_errors_do_not_return_unbounded_page_content():
    pages = {
        "/title": "<title>" + "oversized " * 900 + "</title>",
        "/button": '<button aria-label="' + "oversized " * 900 + '"></button>',
    }
    with fixture_servers(pages) as base, AeroBrowser("turbo", policy=POLICY) as browser:
        for path in pages:
            result = browser.fetch(base + path, max_tokens=512)
            assert result["error"]["code"] == "TOKEN_BUDGET_TOO_SMALL"
            assert "oversized" not in str(result)
            assert_budget(browser.snapshot(max_tokens=8192), 8192)


@pytest.mark.asyncio
async def test_owned_views_reject_foreign_and_concurrent_cursor_reuse(long_site):
    import asyncio

    from aerobrowse.sessions import SessionManager

    manager = SessionManager(allow_networks=("127.0.0.1/32",))
    try:
        sid = await manager.create("reader")
        first = await manager.call(
            "reader", sid, "navigate", long_site + "/form", max_tokens=512
        )
        assert_budget(first, 512)
        options = {"cursor": first["next_cursor"], "max_tokens": 512}
        assert options["cursor"]
        found = await manager.call(
            "reader", sid, "find_text", query="Continue", max_results=1
        )
        assert found["truncated"] and found["request_id"] != first["request_id"]
        assert found["session_id"] == sid and "markdown" not in found
        denied = await manager.call("other", sid, "find_text", query="Continue")
        assert denied["error"]["code"] == "SESSION_NOT_FOUND"
        other = await manager.call("other", sid, "snapshot", **options)
        assert other["error"]["code"] == "SESSION_NOT_FOUND"
        attempts = await asyncio.gather(
            *(manager.call("reader", sid, "snapshot", **options) for _ in range(2))
        )
        good, bad = sorted(attempts, key=lambda p: not p["success"])
        assert_budget(good, 512)
        assert bad["error"]["code"] == "STALE_SNAPSHOT"
        page = await manager.call("reader", sid, "navigate", long_site + "/")
        assert page["success"] and "Done" in page["markdown"]
        replaced = await manager.call("reader", sid, "find_text", query="Continue")
        assert replaced["matches"] == []
        failed = await manager.call("reader", sid, "navigate", "http://127.0.0.2/")
        assert failed["error"]["code"] == "BLOCKED_DESTINATION"
        cleared = await manager.call("reader", sid, "find_text", query="Done")
        assert cleared["error"]["code"] == "NO_ACTIVE_PAGE"
    finally:
        await manager.close_all()


def test_retry_oversized_action_keeps_cursor_and_offsets():
    html = (
        '<button>Small</button><button aria-label="' + "large " * 1200 + '"></button>'
    )
    with (
        fixture_servers({"/": html}) as base,
        AeroBrowser("turbo", policy=POLICY) as browser,
    ):
        first = browser.fetch(base + "/", max_tokens=512)
        assert_budget(first, 512)
        assert [a["label"] for a in first["actions"]] == ["Small"]
        cursor = first["next_cursor"]
        assert cursor
        failed = browser.snapshot(max_tokens=512, cursor=cursor)
        assert failed["error"]["code"] == "TOKEN_BUDGET_TOO_SMALL"
        last = browser.snapshot(max_tokens=4096, cursor=cursor)
        assert_budget(last, 4096)
        assert last["action_offset"] == 1 and not last["next_cursor"]
        assert last["markdown_offset"] == len(first["markdown"])
        assert last["actions"][0]["label"].split() == ["large"] * 1200


def test_rejected_navigation_keeps_the_current_page_and_cursor(long_site):
    with AeroBrowser("turbo", policy=POLICY) as browser:
        page = browser.fetch(long_site + "/form", max_tokens=512)
        assert_budget(page, 512)
        for options in ({"max_tokens": 511}, {"max_tokens": 512, "compact": True}):
            rejected = browser.fetch(long_site + "/", **options)
            assert rejected["error"]["code"] == "INVALID_ARGUMENT"
            assert browser.current_url == page["url"]
            assert browser.active_engine == page["engine"]
        part = browser.snapshot(max_tokens=512, cursor=page["next_cursor"])
        assert_budget(part, 512)
        assert part["snapshot_id"] == page["snapshot_id"]


def test_partial_batch_probe_keeps_its_original_action_offset(monkeypatch):
    from aerobrowse import views

    # A batch of four fits, eight does not. Rechecking the successful
    # refinement must price the same prefix after the count has advanced.
    actions = [{"id": str(i), "label": "shelf " * 60} for i in range(10)]
    capture = views.Capture({"markdown": "", "actions": actions}, None)
    probes = []
    search = views._fit

    def observe(maximum, fits):
        extra = search(maximum, fits)
        if extra:
            probes.append((fits, extra))
        return extra

    monkeypatch.setattr(views, "_fit", observe)
    first = capture.read(512, ("request", "session"))
    split = len(first["actions"])
    assert 4 < split < 8 and first["actions"] == actions[:split]
    second = capture.read(512, ("next", "session"))
    assert second["action_offset"] == split
    assert second["actions"] == actions[split:] and second["next_cursor"] is None
    fits, extra = probes[0]
    assert fits(extra)


def test_oversized_first_control_does_not_encode_a_batch(monkeypatch):
    from aerobrowse import views
    from aerobrowse.errors import AeroError

    action = {"label": "oversized " * 900}
    capture = views.Capture({"markdown": "", "actions": [action] * 256}, None)
    measured = []
    real_measure = views.measure_output

    def record(page):
        measured.append(len(page["actions"]))
        return real_measure(page)

    monkeypatch.setattr(views, "measure_output", record)
    with pytest.raises(AeroError) as error:
        capture.read(512, ("r", "s"))
    assert error.value.code == "TOKEN_BUDGET_TOO_SMALL"
    assert max(measured) <= 1


def test_budgeted_capabilities_and_limits(long_site):
    with AeroBrowser("turbo", policy=POLICY) as browser:
        limits = browser.capabilities()["snapshot_views"]
        assert limits["max_tokens"] == [512, 32768]
        assert limits["max_actions"] == 256 and limits["max_chars"] == 65536
        assert (
            browser.fetch(long_site + "/form", max_tokens=32768)["next_cursor"] is None
        )
        blocked = browser.fetch("http://127.0.0.2/", max_tokens=1024)
        assert blocked["error"]["code"] == "BLOCKED_DESTINATION"
        assert not blocked["markdown"] and not blocked["actions"]


def test_paging_precedes_worker_frame_serialization():
    from aerobrowse.runtime import MAX_FRAME

    label = "inventory shelf " * 512
    count = 520
    # Both label and accessible_name are present on each full static action.
    assert 2 * count * len(label.strip().encode()) > MAX_FRAME
    html = (
        f'<p id="aisle">{label}</p>'
        + '<button aria-labelledby="aisle"></button>' * count
    )
    with (
        fixture_servers({"/": html}) as base,
        AeroBrowser("turbo", policy=POLICY) as browser,
    ):
        first = browser.fetch(base + "/", max_tokens=2048)
        assert_budget(first, 2048)
        assert (
            first["action_count"] == count
            and first["actions"][0]["label"] == label.strip()
        )
        second = browser.snapshot(max_tokens=2048, cursor=first["next_cursor"])
        assert_budget(second, 2048)
        assert second["action_offset"] == len(first["actions"]) > 0
        assert browser.capabilities()["success"]


def test_cursor_rejects_malformed_compact_even_on_cached_pages(long_site):
    with AeroBrowser("turbo", policy=POLICY) as browser:
        first = browser.fetch(long_site + "/form", max_tokens=512)
        cursor = first["next_cursor"]
        invalid = browser.snapshot(max_tokens=512, cursor=cursor, compact=1)
        assert invalid["error"]["code"] == "INVALID_ARGUMENT"
        assert_budget(browser.snapshot(max_tokens=512, cursor=cursor), 512)


def test_diff_replacements_preserve_order_without_exposing_old_text():
    from aerobrowse.views import Capture

    def capture(title, text, labels, previous=None):
        page = {
            "title": title,
            "url": "https://example.org/" + title,
            "markdown": text,
            "actions": [
                {"id": str(i), "label": label} for i, label in enumerate(labels)
            ],
        }
        return Capture(page, previous)

    old = capture("old", "ABremovedCD", ["A", "B", "B", "C"])
    current = capture("new", "ABCD", ["A", "B", "C"], old)
    change = current.read(512, ("r", "s"))
    assert change["changed"] and not change["actions"] and not change["markdown"]
    assert change["changes"] == {
        "title": True,
        "url": True,
        "markdown": {"start": 2, "removed": 7, "inserted": 0},
        "actions": {"start": 2, "removed": 1, "inserted": 0},
    }
    assert "ABremovedCD" not in str(change)
    added = capture("new", "AB中文CD", ["A", "B", "B", "C"], current)
    delta = added.read(512, ("r", "s"))
    assert delta["changes"]["markdown"] == {"start": 2, "removed": 0, "inserted": 2}
    assert delta["markdown"] == "中文" and delta["actions"] == [
        {"id": "2", "label": "B"}
    ]
    assert not delta["changes"]["url"] and not delta["changes"]["title"]


@pytest.mark.asyncio
async def test_envelope_tokenizer_failure_is_a_safe_error(site, monkeypatch):
    from aerobrowse import tokens
    from aerobrowse.sessions import SessionManager

    def unavailable(_):
        raise OSError("unavailable tokenizer details")

    manager = SessionManager(allow_networks=("127.0.0.1/32",))
    try:
        owner = await manager.create("reader")
        with AeroBrowser("turbo", policy=POLICY) as browser:
            with monkeypatch.context() as patch:
                patch.setattr(tokens, "encoding", unavailable)
                sdk = browser.fetch(site + "/form", max_tokens=1024)
                mcp = await manager.call(
                    "reader", owner, "navigate", site + "/form", max_tokens=1024
                )
                for result in (sdk, mcp):
                    assert result["error"]["code"] == "TOKENIZER_ERROR"
                    assert result["session_id"] and result["request_id"]
                    assert "serialized_output" not in result
                    assert "unavailable tokenizer details" not in str(result)
                    assert not result["markdown"] and not result["actions"]
            assert_budget(browser.snapshot(max_tokens=1024), 1024)
            assert_budget(
                await manager.call("reader", owner, "snapshot", max_tokens=1024), 1024
            )
    finally:
        await manager.close_all()
