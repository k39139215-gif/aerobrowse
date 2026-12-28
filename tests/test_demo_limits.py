"""Run the Streamlit entry point with no UI dependencies or external requests."""

import runpy
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import aerobrowse

APP = Path(__file__).resolve().parents[1] / "web_demo" / "app.py"


class Stopped(BaseException):
    pass


def test_demo_counts_failed_attempts_and_limits_reruns_before_browser_start(
    monkeypatch,
):
    st = MagicMock()
    st.session_state = {}
    st.sidebar.selectbox.return_value = "Python.org (Docs & Portal)"
    st.columns.return_value = (nullcontext(), nullcontext())
    st.stop.side_effect = Stopped
    st.button.return_value = True
    monkeypatch.setitem(sys.modules, "streamlit", st)
    monkeypatch.setitem(sys.modules, "pandas", MagicMock())
    browser = MagicMock()
    browser.return_value.__enter__.return_value.fetch.return_value = {"success": False}
    monkeypatch.setattr(aerobrowse, "AeroBrowser", browser)

    def submit():
        with pytest.raises(Stopped):
            runpy.run_path(str(APP))

    for _ in range(7):
        submit()
    assert browser.call_count == 6
    assert "limit" in st.warning.call_args.args[0].lower()
    for _ in range(25):
        st.session_state = {}
        submit()
    assert browser.call_count == 30


def test_rolling_window_is_atomic_and_reopens_without_extending_rejections():
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor

    from web_demo.rate_limit import DemoLimiter

    now = [80.0]
    limiter = DemoLimiter(clock=lambda: now[0])
    sessions = [deque() for _ in range(48)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        delays = list(pool.map(limiter.retry_after, sessions))
    assert delays.count(0) == 30 and delays.count(60) == 18
    assert sum(map(len, sessions)) == 30
    now[0] += 59.1
    assert limiter.retry_after(sessions[0]) == 1
    now[0] += 0.9
    assert limiter.retry_after(sessions[0]) == 0
    assert list(sessions[0]) == [140.0]
