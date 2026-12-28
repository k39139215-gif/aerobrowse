"""Budgeted live snapshots through the public SDK and real Python stdio MCP."""

import sys

import pytest

from aerobrowse import AeroBrowser
from aerobrowse.runtime import ResourceLimits
from aerobrowse.security import NetworkPolicy
from benchmarks.agent.workflows import MCPBrowser
from benchmarks.compatibility.fixtures import fixture_servers

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(sys.platform != "linux", reason="isolated Chromium"),
]


def test_live_diff_ignores_id_churn_but_keeps_changed_controls_executable(site):
    with AeroBrowser(
        "fidelity",
        policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
        resource_limits=ResourceLimits(processes=256),
    ) as browser:
        first = browser.fetch(site + "/form", max_tokens=1500)
        assert first["success"] and not first["next_cursor"]
        same = browser.snapshot(max_tokens=512, since=first["snapshot_id"])
        assert same["success"] and not same["changed"]
        assert same["generation"] != first["generation"]
        assert same["markdown"] == "" and same["actions"] == []
        assert same["serialized_output"]["tokens"] <= 512
        assert (
            browser.click(first["actions"][2]["id"], first["generation"])["error"][
                "code"
            ]
            == "STALE_ACTION_ID"
        )
        fresh = browser.snapshot(max_tokens=1500)
        checkbox = fresh["actions"][2]
        assert browser.check(checkbox["id"], True, fresh["generation"])["success"]
        diff = browser.snapshot(max_tokens=800, since=fresh["snapshot_id"])
        assert diff["success"] and diff["changed"]
        assert diff["changes"]["actions"] == {"start": 2, "removed": 1, "inserted": 1}
        assert diff["markdown"] == ""
        (changed,) = diff["actions"]
        assert changed["checked"] and changed["label"] == checkbox["label"]
        assert browser.check(changed["id"], False, diff["generation"])["success"]
        assert browser.new_tab(site + "/form")["success"]
        stale = browser.snapshot(max_tokens=800, since=diff["snapshot_id"])
        assert stale["error"]["code"] == "STALE_SNAPSHOT"


def test_stdio_mcp_paging_and_long_text_replacement():
    text = "注文番号 42 🌏 " * 200
    html = (
        "<title>Reader</title><button onclick=\"document.querySelector('p').textContent="
        "'"
        + text
        + "'\">Change</button><p>Draft</p><div hidden>Private</div>"
        + "<article>Unchanged context</article>" * 400
    )
    with fixture_servers({"/reader": html}) as base:
        browser = MCPBrowser()
        try:
            invalid = browser.call(
                "browser_navigate", url=base + "/reader", compact=True, max_tokens=600
            )
            assert invalid["error"]["code"] == "INVALID_ARGUMENT" and not browser.sid
            page = browser.call(
                "browser_navigate", url=base + "/reader", force_js=True, max_tokens=600
            )
            assert page["success"] and page["next_cursor"] and page["actions"]
            found = browser.call(
                "browser_find_text", query="Unchanged context", max_results=1
            )
            assert found["matches"] and found["truncated"]
            assert found["request_id"] and found["request_id"] != page["request_id"]
            part = browser.call(
                "browser_snapshot", cursor=page["next_cursor"], max_tokens=600
            )
            assert part["generation"] == page["generation"] and part["next_cursor"]
            assert browser.click(page["actions"][0]["id"], page["generation"])[
                "success"
            ]
            stale = browser.call(
                "browser_snapshot", cursor=part["next_cursor"], max_tokens=600
            )
            assert stale["error"]["code"] == "STALE_SNAPSHOT"
            diff = browser.call(
                "browser_snapshot", since=page["snapshot_id"], max_tokens=600
            )
            assert diff["changed"] and diff["changes"]["markdown"]["removed"] == 5
            assert diff["changes"]["markdown"]["inserted"] == len(text.rstrip())
            parts = []
            while True:
                assert diff["content_trust"] == "untrusted_page_data"
                assert diff["serialized_output"]["tokens"] <= 600
                assert "Private" not in str(diff) and "Unchanged context" not in str(
                    diff
                )
                assert not diff["actions"] and len(parts) < 30
                parts.append(diff["markdown"])
                if not diff["next_cursor"]:
                    break
                diff = browser.call(
                    "browser_snapshot", cursor=diff["next_cursor"], max_tokens=600
                )
            assert len(parts) > 1 and "".join(parts) == text.rstrip()
        finally:
            browser.close()
