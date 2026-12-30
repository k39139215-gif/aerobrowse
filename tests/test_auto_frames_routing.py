"""The Auto policy must not turn a failed fetch into a second network attempt."""

import sys

import pytest

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import fixture_servers


def test_static_only_mode_and_hidden_frames_do_not_launch_chromium(monkeypatch):
    def unexpected(self):
        pytest.fail("Unexpected Fidelity launch")

    monkeypatch.setattr(AeroBrowser, "_get_fidelity", unexpected)
    pages = {
        "/visible": "<p>Visible</p><iframe src='/frame'></iframe>",
        "/hidden": "<p>Visible</p><section hidden><iframe src='/frame'></iframe></section>",
    }
    policy = NetworkPolicy(allow_networks=("127.0.0.1/32",))
    with fixture_servers(pages) as base:
        with AeroBrowser(default_mode="turbo", policy=policy) as turbo:
            first = turbo.fetch(base + "/visible")
            assert first["success"]
            assert first["engine"] == "turbo"
            assert first["static_incomplete_reasons"] == ["iframe"]
        with AeroBrowser(policy=policy) as auto:
            first = auto.fetch(base + "/hidden")
            assert first["success"]
            assert first["engine"] == "turbo"
            denied = {
                "success": False,
                "static_incomplete_reasons": ["iframe"],
                "error": {"code": "BLOCKED_DESTINATION"},
            }
            monkeypatch.setattr(auto.turbo, "fetch", lambda url: denied)
            failed = auto.fetch(base + "/visible")
            assert not failed["success"]
            assert failed["error"] == denied["error"]
            assert not auto.snapshot()["success"]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux quota enforcement")
def test_auto_frame_requires_delegation_even_for_compact_output(monkeypatch):
    from aerobrowse import AeroBrowser as PublicBrowser

    monkeypatch.delenv("AEROBROWSE_CGROUP_ROOT", raising=False)
    with (
        fixture_servers() as base,
        PublicBrowser(
            policy=NetworkPolicy(allow_networks=("127.0.0.1/32",))
        ) as browser,
    ):
        first = browser.fetch(base + "/same-frame-ssr", compact=True)
        assert not first["success"], first
        assert first["error"]["code"] == "RESOURCE_ISOLATION_UNAVAILABLE"
        assert not browser.snapshot()["success"]
