"""Deterministic browser fixtures. Never use third-party sites in CI."""

import os
import sys
import time

import pytest

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy

pytestmark = pytest.mark.browser


@pytest.fixture
def browser():
    if sys.platform != "linux":
        pytest.skip("OS-isolated Chromium requires Linux; refusal tested separately")
    value = AeroBrowser(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    yield value
    value.close()


def action(snapshot, name):
    return next(a["id"] for a in snapshot["actions"] if a["label"] == name)


def test_handoff_and_live_actions(browser, site):
    first = browser.fetch(site + "/form")
    assert first["success"] and first["engine"] == "turbo"
    synced = browser.click("1")
    assert synced["error"]["code"] == "STALE_ACTION_ID"
    assert synced["synchronized"] and synced["engine"] == "fidelity"
    old = action(synced, "Name")
    filled = browser.fill(old, '\\";window.injected=true;//', synced["generation"])
    assert filled["success"]
    assert "window.injected" not in str(filled)
    stale = browser.click(old, synced["generation"])
    assert stale["error"]["code"] == "STALE_ACTION_ID"
    selected = browser.select(action(filled, "Choice"), "b", filled["generation"])
    assert selected["success"]
    checked = browser.perform(
        "check", action(selected, "Agree"), True, selected["generation"]
    )
    assert checked["success"]
    clicked = browser.click(action(checked, "Update"), checked["generation"])
    assert clicked["success"] and "Changed by JavaScript" in clicked["markdown"]
    assert browser._fidelity.current_page.evaluate("window.injected === true") is False
    assert browser.scroll(y=20)["success"]


def test_hover_supports_css_disclosure_without_arbitrary_selectors(browser, site):
    snap = browser.fetch(site + "/form", force_fidelity=True)
    assert snap["success"]
    page = browser._fidelity.current_page
    page.evaluate("""() => {
        const trigger = document.querySelector("button");
        trigger.id = "hover-trigger";
        const style = document.createElement("style");
        style.textContent = "#hover-menu{display:none}#hover-trigger:hover + #hover-menu{display:block}";
        document.head.append(style);
        const menu = document.createElement("div");
        menu.id = "hover-menu";
        menu.textContent = "Hover menu opened";
        trigger.after(menu);
    }""")
    fresh = browser.snapshot()
    result = browser.hover(action(fresh, "Update"), fresh["generation"])
    assert result["success"]
    assert (
        page.evaluate("getComputedStyle(document.querySelector('#hover-menu')).display")
        == "block"
    )


def test_dynamic_staleness_and_cleanup(browser, site):
    snap = browser.fetch(site + "/form", force_fidelity=True)
    assert snap["success"]
    page = browser._fidelity.current_page
    page.evaluate(
        "document.querySelector('button').outerHTML='<button>Replacement</button>'"
    )
    result = browser.click(action(snap, "Update"), snap["generation"])
    assert result["error"]["code"] == "STALE_ACTION_ID"
    browser.close()
    assert browser._fidelity is None


def test_host_private_network_is_blocked_without_allowlist(site):
    browser = AeroBrowser(default_mode="fidelity")
    try:
        result = browser.fetch(site)
        assert result["error"]["code"] == "BLOCKED_DESTINATION"
    finally:
        browser.close()


def test_live_links_redact_sensitive_components(browser, site):
    snap = browser.fetch(site + "/form", force_fidelity=True)
    assert snap["success"]
    browser._fidelity.current_page.evaluate(
        """document.body.insertAdjacentHTML(
            'beforeend',
            '<a href="https://user:secret@example.com/path?token=SECRET#SECRET">Safe label</a>'
        )"""
    )
    snap = browser.snapshot()
    link = next(a for a in snap["actions"] if a["label"] == "Safe label")
    assert link["href"] == "https://example.com/path"
    assert "SECRET" not in str(snap) and "user:secret" not in str(snap)


def test_mutate_then_restore_invalidates_action(browser, site):
    snap = browser.fetch(site + "/form", force_fidelity=True)
    assert snap["success"]
    browser._fidelity.current_page.evaluate(
        "const b=document.querySelector('button');const old=b.textContent;b.textContent='Temporary';b.textContent=old"
    )
    result = browser.click(action(snap, "Update"), snap["generation"])
    assert result["error"]["code"] == "STALE_ACTION_ID"


def test_http_only_cookie_jar_is_isolated_and_survives_browser_restart(site):
    first = AeroBrowser(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    try:
        login = first.fetch(site + "/set-http-cookie", force_fidelity=True)
        assert login["success"]
        own_session = first.fetch(site + "/whoami-http", force_fidelity=True)
        assert own_session["success"]
        assert "authenticated" in own_session["markdown"], (
            first._fidelity._cookie_store_error
        )

        # A browser process crash must not discard this AeroBrowser session's jar.
        first._fidelity.browser.close()
        disconnected = first.fetch(site + "/whoami-http", force_fidelity=True)
        assert disconnected["error"]["code"] == "BROWSER_CRASHED"
        recovered = first.fetch(site + "/whoami-http", force_fidelity=True)
        assert recovered["success"]
        assert "authenticated" in recovered["markdown"]
    finally:
        first.close()

    second = AeroBrowser(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    try:
        other_session = second.fetch(site + "/whoami-http", force_fidelity=True)
        assert other_session["success"], other_session.get("error")
        assert "anonymous" in other_session["markdown"]
    finally:
        second.close()


def test_disconnected_chromium_is_reported_then_recreated(browser, site):
    first = browser.fetch(site + "/form", force_fidelity=True)
    assert first["success"]

    browser._fidelity.browser.close()
    disconnected = browser.fetch(site + "/form", force_fidelity=True)
    assert not disconnected["success"]
    assert disconnected["error"]["code"] == "BROWSER_CRASHED"

    recovered = browser.fetch(site + "/form", force_fidelity=True)
    assert recovered["success"] and recovered["engine"] == "fidelity"


def test_close_reaps_browser_processes_and_launcher_directory(browser, site):
    import psutil

    baseline = {process.pid for process in psutil.Process().children(recursive=True)}
    page = browser.fetch(site + "/form", force_fidelity=True)
    assert page["success"]

    spawned = {
        process.pid for process in psutil.Process().children(recursive=True)
    } - baseline
    assert spawned, "Expected Playwright/Chromium child processes after launch"

    launcher_directory = browser._fidelity.launcher.directory.name
    browser.close()
    assert not os.path.exists(launcher_directory)

    deadline = time.monotonic() + 5
    alive = set(spawned)
    while alive and time.monotonic() < deadline:
        alive = set()
        for pid in spawned:
            try:
                process = psutil.Process(pid)
                if process.is_running() and process.status() != psutil.STATUS_ZOMBIE:
                    alive.add(pid)
            except psutil.NoSuchProcess:
                pass
        if alive:
            time.sleep(0.05)

    assert not alive, f"Browser child processes survived close(): {sorted(alive)}"
