import os
import sys

import pytest

from aerobrowse.fidelity import FidelityEngine
from aerobrowse.security import NetworkPolicy

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(sys.platform != "linux", reason="Linux isolated browser"),
]


def test_failed_sandbox_launch_refuses_navigation_and_can_retry(
    site, monkeypatch, tmp_path
):
    denied = tmp_path / "denied-browser"
    denied.write_text("#!/bin/sh\nexit 1\n")
    os.chmod(denied, 0o700)
    engine = FidelityEngine(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    launch = engine.launcher.create
    monkeypatch.setattr(engine.launcher, "create", lambda browser: str(denied))
    try:
        result = engine.navigate(site + "/form")
        assert result["error"]["code"] == "NETWORK_ISOLATION_UNAVAILABLE"
        assert engine.browser is None
        assert engine.playwright is None
        assert not engine.tabs()["tabs"]
        monkeypatch.setattr(engine.launcher, "create", launch)
        recovered = engine.navigate(site + "/form")
        assert recovered["success"], recovered
        assert "Original" in recovered["markdown"]
    finally:
        engine.close()
