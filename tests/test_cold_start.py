"""Cold-path contracts. Synchronize on work in progress, never on elapsed speed."""

import asyncio
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from aerobrowse import tokens
from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy, SafeTransport


def isolated(script, *args):
    result = subprocess.run(
        [sys.executable, "-c", script, *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_static_defers_parser_until_response_and_dns_pool_until_hostname(site):
    isolated(
        """
import sys
from aerobrowse import security
from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy
with AeroBrowser('turbo', policy=NetworkPolicy(allow_networks=('127.0.0.1/32',))) as browser:
    assert 'bs4' not in sys.modules
    assert 'tiktoken' not in sys.modules
    assert 'concurrent.futures.thread' not in sys.modules
    page = browser.fetch(sys.argv[1])
    assert page['success'] and 'Form fixture' in page['markdown']
    assert security._dns_workers is None
    assert 'playwright' not in sys.modules
""",
        site + "/form",
    )


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="Linux Fidelity integration")
def test_fidelity_defers_parser_through_capture_until_first_snapshot(site):
    isolated(
        """
import sys
from aerobrowse.fidelity import FidelityEngine
from aerobrowse.security import NetworkPolicy

engine = FidelityEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
try:
    engine.start_browser(screenshot_batch=True)
    index, png = engine.capture_next(
        [(1, sys.argv[1])], concurrency=2, viewport=(320, 240), full_page=False
    )
    assert index == 1 and png.startswith(b'\\x89PNG')
    assert 'aerobrowse.pruner' not in sys.modules
    assert 'bs4' not in sys.modules

    page = engine.navigate(sys.argv[1])
    assert page['success'] and 'Form fixture' in page['markdown']
    assert 'bs4' in sys.modules
    pruner = engine.pruner
    assert engine.snapshot()['markdown'] == page['markdown']
    assert engine.pruner is pruner
finally:
    engine.close()
""",
        site + "/form",
    )


def test_engine_import_defers_static_transport_modules():
    isolated(
        """
import sys
from aerobrowse.engine import AeroBrowser
assert 'aerobrowse.security' not in sys.modules
assert 'aerobrowse.tokens' not in sys.modules
assert 'aerobrowse.turbo' not in sys.modules
assert 'http.client' not in sys.modules
assert 'ssl' not in sys.modules
assert AeroBrowser.__name__ == 'AeroBrowser'
"""
    )


def test_default_engine_construction_defers_static_transport_modules():
    isolated(
        """
import sys
from aerobrowse.engine import AeroBrowser
with AeroBrowser():
    assert 'aerobrowse.security' not in sys.modules
    assert 'aerobrowse.tokens' not in sys.modules
    assert 'aerobrowse.turbo' not in sys.modules
    assert 'http.client' not in sys.modules
    assert 'ssl' not in sys.modules
"""
    )


def test_prepared_static_worker_with_quotas_leaves_playwright_unloaded():
    isolated(
        """
import sys
from aerobrowse.engine import AeroBrowser
from aerobrowse.runtime import _execute
with AeroBrowser() as browser:
    assert _execute(browser, 'prepare', [], {}, True)['success']
    assert 'playwright' not in sys.modules
    assert browser._fidelity is None
    assert browser.current_url is None
"""
    )


@pytest.fixture
def cold(monkeypatch):
    # Hold real vocabulary I/O while a request or second reader enters.
    started, release = threading.Event(), threading.Event()
    calls = []
    original = tokens.files

    def gated(package):
        calls.append(threading.current_thread())
        started.set()
        if not release.wait(10):
            raise TimeoutError("vocabulary load blocked the caller")
        return original(package)

    tokens.encoding.cache_clear()
    monkeypatch.setattr(tokens, "files", gated)
    try:
        yield started, release, calls
    finally:
        release.set()
        for thread in calls:
            if thread is not threading.current_thread():
                thread.join(10)
        tokens.encoding.cache_clear()


@pytest.mark.usefixtures("python_turbo")
def test_fetch_starts_one_load_before_network_and_shares_with_real_use(
    site, cold, monkeypatch
):
    started, release, calls = cold
    with AeroBrowser(
        "turbo", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        request = browser.turbo.transport.request

        def fetch(*args, **kwargs):
            try:
                assert started.wait(2), "no tokenizer work during request"
                assert calls[0].daemon
                return request(*args, **kwargs)
            finally:
                release.set()

        monkeypatch.setattr(browser.turbo.transport, "request", fetch)
        result = browser.fetch(site + "/form")
        assert result["success"] and result["extracted_tokens"] > 0
        assert (
            result["serialized_output"]
            == tokens.measure_output(result)["serialized_output"]
        )
        assert len(calls) == 1


def test_concurrent_first_use_constructs_one_encoder(cold):
    started, release, calls = cold
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(tokens.encoding, "cl100k_base") for _ in range(4)]
        try:
            assert started.wait(3)
        finally:
            release.set()
        assert len({id(f.result()) for f in futures}) == 1
        assert len(calls) == 1


def test_mcp_lifespan_warms_on_daemon_without_reserving_session(cold, monkeypatch):
    from aerobrowse import mcp_server
    from aerobrowse.sessions import SessionManager

    started, release, calls = cold
    manager = SessionManager()
    monkeypatch.setattr(mcp_server, "sessions", manager)

    async def run():
        async with mcp_server.lifespan(mcp_server.mcp):
            assert await asyncio.to_thread(started.wait, 3)
            assert calls[0].daemon and calls[0] is not threading.current_thread()
            assert not manager.active_sessions and manager._prepared_worker is None
            release.set()
            page = tokens.finish_response({"success": True}, "req", "sid")
            assert page["serialized_output"]["tokens"] > 0
            assert len(calls) == 1

    asyncio.run(run())


def test_failed_prewarm_is_quiet_and_real_fetch_returns_tokenizer_error(
    site, monkeypatch
):
    failures = []
    monkeypatch.setattr(threading, "excepthook", failures.append)
    tokens.encoding.cache_clear()

    def unavailable(_):
        raise OSError("private failure detail")

    monkeypatch.setattr(tokens, "files", unavailable)
    try:
        with AeroBrowser(
            "turbo", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
        ) as browser:
            result = browser.fetch(site + "/form")
        assert result["error"]["code"] == "TOKENIZER_ERROR"
        assert (
            not result["success"] and not result["markdown"] and not result["actions"]
        )
        assert (
            "serialized_output" not in result
            and "private failure detail" not in str(result)
        )
        assert not failures
    finally:
        tokens.encoding.cache_clear()


def test_default_tls_context_shared_across_transports(monkeypatch):
    import ssl

    from aerobrowse import security

    monkeypatch.setattr(security, "_tls_context", None)

    transports = [SafeTransport() for _ in range(8)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        contexts = list(pool.map(lambda t: t._https_context(), transports))
    assert all(c is contexts[0] for c in contexts)
    assert contexts[0].check_hostname and contexts[0].verify_mode == ssl.CERT_REQUIRED
    custom = ssl.create_default_context()
    transports[0]._tls_context = custom
    assert transports[0]._https_context() is custom
    assert transports[1]._https_context() is contexts[0]


@pytest.mark.parametrize("path", ["live", "supervised"])
def test_fetch_overlaps_live_or_supervised_startup(path, cold, monkeypatch):
    from aerobrowse import sdk
    from aerobrowse.errors import AeroError

    started, release, calls = cold

    def inspect_startup(*args, **kwargs):
        try:
            assert started.wait(2), "tokenizer did not overlap startup"
            assert calls[0].daemon
        finally:
            release.set()
        raise AeroError("STOP", "Do not launch a browser in this test")

    if path == "live":
        with AeroBrowser("fidelity") as browser:
            monkeypatch.setattr(browser, "_get_fidelity", inspect_startup)
            with pytest.raises(AeroError, match="Do not launch"):
                browser.fetch("https://example.org/")
    else:
        with sdk.AeroBrowser("turbo") as browser:
            monkeypatch.setattr(browser._worker, "call", inspect_startup)
            assert browser.fetch("https://example.org/")["error"]["code"] == "STOP"
    assert tokens.encoding("cl100k_base") and len(calls) == 1


def test_final_envelope_failure_does_not_publish_an_unmeasured_page(site, monkeypatch):
    from aerobrowse import engine
    from aerobrowse.errors import AeroError

    def unavailable(page):
        raise AeroError("TOKENIZER_ERROR", "Token measurement failed")

    monkeypatch.setattr(engine, "measure_output", unavailable)
    with AeroBrowser(
        "turbo", policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
    ) as browser:
        result = browser.fetch(site)
        assert result["error"]["code"] == "TOKENIZER_ERROR"
        assert not result["markdown"] and "serialized_output" not in result
        assert browser.snapshot()["error"]["code"] == "NO_ACTIVE_PAGE"


def test_mcp_thread_start_failure_is_nonfatal(monkeypatch):
    from aerobrowse import mcp_server
    from aerobrowse.sessions import SessionManager

    starts = []

    def unavailable(thread):
        starts.append(thread)
        raise RuntimeError("thread unavailable")

    async def run():
        manager = SessionManager()
        monkeypatch.setattr(mcp_server, "sessions", manager)
        tokens.encoding.cache_clear()
        with monkeypatch.context() as patch:
            patch.setattr(threading.Thread, "start", unavailable)
            async with mcp_server.lifespan(mcp_server.mcp):
                assert len(starts) == 1 and starts[0].daemon
                assert tokens.measure("test", "test")["original_tokens"] == 1

    asyncio.run(run())
