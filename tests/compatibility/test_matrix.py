"""Ground truth is independent of extraction output; misses are real failures."""

import sys
from urllib.parse import urlsplit

import pytest
from test_frameworks import server

from aerobrowse.engine import AeroBrowser
from aerobrowse.output import compact_snapshot
from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import cases, fixture_servers


@pytest.fixture(scope="module")
def owned():
    with fixture_servers() as base:
        yield base


@pytest.mark.parametrize(
    "case", [c for c in cases() if "feature" in c], ids=lambda c: c["id"]
)
def test_escalation_matches_delivery(case, owned):
    with AeroBrowser(
        default_mode="turbo", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        result = browser.fetch(owned + "/" + case["id"])
        assert result["success"], result
        assert result["needs_fidelity"] is case["needs_fidelity"]
        expected = ["javascript_shell"] if case["rendering"] == "csr" else []
        if case["feature"] in {"same-frame", "cross-frame"} and not expected:
            expected = ["iframe"]
        if case["feature"] == "shadow" and not expected:
            expected = ["declarative_shadow"]
        if case["feature"] == "lazy" and not expected:
            expected = ["pending_content"]
        assert result.get("static_incomplete_reasons") == expected
        assert compact_snapshot(result)["static_incomplete_reasons"] == expected


def test_lazy_ssr_fixture_defers_late_content_until_hydration(owned):
    with AeroBrowser(
        default_mode="turbo", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        result = browser.fetch(owned + "/lazy-ssr")
        assert result["success"] and not result["needs_fidelity"]
        assert "Hydrated catalog" in result["markdown"]
        assert "Late balance 84" not in result["markdown"]


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="isolated Linux Chromium")
@pytest.mark.parametrize(
    "case", [c for c in cases() if "framework" in c], ids=lambda c: c["id"]
)
def test_framework_escalation(case):
    with (
        server(case["framework"]) as base,
        AeroBrowser(
            default_mode="turbo", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
        ) as browser,
    ):
        result = browser.fetch(base)
        assert result["success"], result
        assert result["needs_fidelity"] is case["needs_fidelity"]
        expected = ["javascript_shell"] if case["rendering"] == "csr" else []
        if case["framework"] == "angular":
            expected.append("custom_element")
        assert result.get("static_incomplete_reasons") == expected


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="isolated Linux Chromium")
@pytest.mark.parametrize(
    "case", [c for c in cases() if "feature" in c], ids=lambda c: c["id"]
)
def test_browser_matches_registered_truth(case, owned):
    import json

    with AeroBrowser(
        default_mode="fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        result = browser.fetch(owned + "/" + case["id"])
        assert result["success"], result
        browser._fidelity.current_page.wait_for_selector(
            case["ready"], state="attached", timeout=10000
        )
        result = browser.snapshot()
        assert result["success"], result
        assert "static_incomplete_reasons" not in result
        missing = [
            text for text in case["must_appear"] if text not in result["markdown"]
        ]
        output = json.dumps(
            {k: result.get(k) for k in ("markdown", "title", "actions", "tables")}
        )
        leaks = [text for text in case["must_not_appear"] if text in output]
        expected = sorted(
            (a["label"], a["href"].replace("{base}", owned)) for a in case["actions"]
        )
        actual = sorted((a["label"], a["href"]) for a in result["actions"])
        assert (missing, leaks, actual) == ([], [], expected)
        for cell in case["table_cells"]:
            got = result["tables"][cell["table"]]["rows"][cell["row"]][cell["cell"]]
            for key, value in cell.items():
                if key in {"table", "row", "cell"}:
                    continue
                actual_value = (
                    [h["text"] for h in got["inferred_headers"]]
                    if key == "header_texts"
                    else got[key]
                )
                assert actual_value == value
        if transition := case.get("transition"):
            target = next(
                a for a in result["actions"] if a["label"] == transition["label"]
            )
            result = browser.click(target["id"], result["generation"])
            assert result["success"], result
            assert urlsplit(result["url"]).path == transition["url_path"]
            assert all(text in result["markdown"] for text in transition["must_appear"])


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="isolated Linux Chromium")
@pytest.mark.parametrize("kind", ["shadow", "frame"])
def test_nested_actions_preserve_identity_visibility_and_invalidation(kind, owned):
    with AeroBrowser(
        default_mode="fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        assert browser.fetch(owned + "/forms-ssr")["success"]
        page = browser._fidelity.current_page
        if kind == "shadow":
            page.evaluate(
                """() => {const host=document.createElement('section');host.id='nested';document.body.append(host);host.attachShadow({mode:'open'}).innerHTML=`<button onclick="this.textContent='Activated'">Open <span hidden>LABEL_SECRET</span>now</button><div hidden><a href='/nested-secret'>NESTED_SECRET</a></div>`;}"""
            )
            root = "document.querySelector('#nested').shadowRoot"
        else:
            page.evaluate(
                """() => {const host=document.createElement('iframe');host.id='nested';host.src='/frame';document.body.append(host);} """
            )
            page.wait_for_function(
                "document.querySelector('#nested').contentDocument?.URL.endsWith('/frame')"
            )
            page.evaluate(
                """document.querySelector('#nested').contentDocument.body.innerHTML=`<button onclick="this.textContent='Activated'">Open <span hidden>LABEL_SECRET</span>now</button><div hidden><a href='/nested-secret'>NESTED_SECRET</a></div>`"""
            )
            root = "document.querySelector('#nested').contentDocument"
        first = browser.snapshot()
        assert "NESTED_SECRET" not in str(first) and "LABEL_SECRET" not in str(first)
        target = next(a for a in first["actions"] if a["label"] == "Open now")
        assert browser.click(target["id"], first["generation"])["success"]
        assert (
            page.evaluate(root + ".querySelector('button').textContent") == "Activated"
        )
        stale = browser.snapshot()
        target = next(a for a in stale["actions"] if a["label"] == "Activated")
        page.evaluate(root + ".querySelector('button').setAttribute('data-change','1')")
        rejected = browser.click(target["id"], stale["generation"])
        assert rejected["error"]["code"] == "STALE_ACTION_ID"
        page.evaluate("document.querySelector('#nested').hidden=true")
        hidden = browser.snapshot()
        assert not any(a["label"] == "Activated" for a in hidden["actions"])
        assert "Activated" not in hidden["markdown"]


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="isolated Linux Chromium")
def test_snapshot_does_not_run_custom_element_constructors(owned):
    with AeroBrowser(
        default_mode="fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        assert browser.fetch(owned + "/forms-ssr")["success"]
        page = browser._fidelity.current_page
        page.evaluate(
            """() => {window.constructions=0;customElements.define('owned-card',class extends HTMLElement {constructor(){super();window.constructions++}});document.body.append(document.createElement('owned-card'));} """
        )
        before = page.evaluate("window.constructions")
        assert browser.snapshot()["success"]
        assert page.evaluate("window.constructions") == before


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="isolated Linux Chromium")
def test_frame_navigation_invalidates_exact_node(owned):
    with AeroBrowser(
        default_mode="fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        assert browser.fetch(owned + "/same-frame-ssr")["success"]
        page = browser._fidelity.current_page
        page.wait_for_selector('body[data-ready="true"]')
        snapshot = browser.snapshot()
        target = next(a for a in snapshot["actions"] if a["label"] == "Frame report")
        page.evaluate(
            "document.querySelector('iframe').contentWindow.location.reload()"
        )
        page.wait_for_timeout(300)
        result = browser.click(target["id"], snapshot["generation"])
        assert result["error"]["code"] == "STALE_ACTION_ID"


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="isolated Linux Chromium")
@pytest.mark.parametrize("rendering", ["ssr", "csr"])
def test_form_actions_update_live_state(rendering, owned):
    with AeroBrowser(
        default_mode="fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        assert browser.fetch(owned + "/forms-" + rendering)["success"]
        page = browser._fidelity.current_page
        page.wait_for_selector('body[data-ready="true"]')
        for label, operation, value in [
            ("Full name", "fill", "Ada"),
            ("Choice", "select", "b"),
            ("Accept terms", "check", True),
            ("Business", "check", True),
        ]:
            snapshot = browser.snapshot()
            target = next(a for a in snapshot["actions"] if a["label"] == label)
            assert browser.perform(
                operation, target["id"], value, snapshot["generation"]
            )["success"]
        assert page.locator("#full-name").input_value() == "Ada"
        assert page.locator("select").input_value() == "b"
        assert page.locator("[type=checkbox]").is_checked()
        assert page.locator("[value=b][type=radio]").is_checked()
        snapshot = browser.snapshot()
        disabled = next(
            a for a in snapshot["actions"] if a["label"] == "Disabled action"
        )
        assert (
            browser.click(disabled["id"], snapshot["generation"])["error"]["code"]
            == "ELEMENT_DISABLED"
        )
        snapshot = browser.snapshot()
        submit = next(a for a in snapshot["actions"] if a["label"] == "Send form")
        result = browser.click(submit["id"], snapshot["generation"])
        assert result["success"] and "Form submitted" in result["markdown"]
