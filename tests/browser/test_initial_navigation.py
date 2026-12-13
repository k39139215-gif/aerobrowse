"""Check the first response without a ready selector or a second snapshot."""

import sys
import time

import pytest

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import cases, fixture_servers
from benchmarks.compatibility.metrics import score

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(sys.platform != "linux", reason="isolated Chromium"),
]


@pytest.fixture(scope="module")
def browser():
    with AeroBrowser(
        default_mode="fidelity", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as client:
        yield client


@pytest.mark.parametrize(
    "case", [c for c in cases() if c.get("feature") == "lazy"], ids=lambda c: c["id"]
)
def test_first_response_matches_delayed_oracle(browser, case):
    with fixture_servers() as origin:
        first = browser.fetch(origin + "/" + case["id"])
        assert first["success"], first
        metrics = score(case, first, origin)
        assert not metrics["missing_strings"] and not metrics["missing_actions"], (
            metrics
        )
        assert not metrics["leaked_strings"] and not metrics["extra_actions"]


def test_first_response_waits_for_child(browser, site):
    first = browser.fetch(site + "/pending-frame")
    assert first["success"] and "Save" in first["markdown"], first
    assert "Offscreen draft" not in str(first)
    (action,) = first["actions"]
    clicked = browser.click(action["id"], first["generation"])
    assert clicked["success"] and "Saved" in clicked["markdown"]
    assert (
        browser.click(action["id"], first["generation"])["error"]["code"]
        == "STALE_ACTION_ID"
    )


def test_busy_region_through_supervised_sdk():
    from aerobrowse import AeroBrowser as PublicBrowser
    from aerobrowse.runtime import ResourceLimits

    html = """<div aria-busy=true>Loading</div><script>
        const region=document.querySelector('div');
        setTimeout(()=>{region.innerHTML='<button disabled>Refresh</button>';
        region.removeAttribute('aria-busy')},300)</script>"""
    with (
        fixture_servers({"/busy": html, "/setup": "<p>Ready</p>"}) as base,
        PublicBrowser(
            default_mode="fidelity",
            policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
            resource_limits=ResourceLimits(processes=256),
        ) as client,
    ):
        assert client.fetch(base + "/setup")["success"]
        first = client.fetch(base + "/busy")
        assert first["success"] and "Refresh" in first["markdown"], first
        assert first["actions"][0]["disabled"]


def test_noisy_unfilled_regions_have_one_deadline(browser):
    html = "<p>Pending</p>" + "<section></section>" * 100
    html += """<script>setInterval(()=>document.body.dataset.tick=Date.now(),10)
        setTimeout(()=>document.querySelector('p').textContent='Updated',200)</script>"""
    with fixture_servers({"/empty": html, "/warm": "<p>Start</p>"}) as base:
        assert browser.fetch(base + "/warm")["success"]
        start = time.monotonic()
        first = browser.fetch(base + "/empty")
        assert first["success"] and "Updated" in first["markdown"], first
        assert first["elapsed_ms"] >= 350
        assert time.monotonic() - start < 3
        assert browser.snapshot()["success"]


def test_ready_pages_and_explicit_load_do_not_wait_for_timers(browser, monkeypatch):
    from aerobrowse.actions import ActionContext

    original = ActionContext.snapshot
    waits = []

    def capture(context, *args, **kwargs):
        waits.append(kwargs.get("wait_ms", 0))
        return original(context, *args, **kwargs)

    monkeypatch.setattr(ActionContext, "snapshot", capture)
    pages = {
        "/complete": "<main>Ready</main><section hidden></section><script></script>",
        "/explicit": "<main>Ready</main><section></section><script></script>",
    }
    with fixture_servers(pages) as base:
        first = browser.fetch(base + "/complete")
        assert first["success"] and waits[-1] > 0
        # A ready document must return synchronously even when given a budget.
        context = browser._fidelity._action_context
        assert context._evaluate(
            "!(globalThis.__aeroState.snapshot('probe',500000,400) instanceof Promise)"
        )
        immediate = browser._fidelity.navigate(base + "/explicit", wait_until="load")
        assert immediate["success"] and waits[-1] == 0
        assert browser.snapshot()["success"] and waits[-1] == 0
