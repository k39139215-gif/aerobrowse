import pytest

from aerobrowse.engine import AeroBrowser


@pytest.mark.parametrize("operation", ["network_requests", "console_messages"])
def test_diagnostics_do_not_launch_browser_or_promote_turbo(operation):
    with AeroBrowser() as browser:
        result = getattr(browser, operation)()
        assert result["error"]["code"] == "NO_ACTIVE_PAGE"
        assert browser._fidelity is None
        browser.current_url = "https://example.com/"
        browser.active_engine = "turbo"
        result = getattr(browser, operation)()
        assert result["error"]["code"] == "FIDELITY_REQUIRED"
        assert browser._fidelity is None
