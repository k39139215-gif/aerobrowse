from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import cases, fixture_servers
from benchmarks.compatibility.metrics import score
from experiments.engine_spike.runtime import ExperimentalBrowser


def _case(identifier):
    return next(case for case in cases() if case["id"] == identifier)


def test_same_origin_frame_content_is_visible_and_scored():
    for identifier in ("same-frame-ssr", "same-frame-csr"):
        case = _case(identifier)
        with (
            fixture_servers() as base,
            ExperimentalBrowser(
                NetworkPolicy(allow_networks=("127.0.0.1/32",))
            ) as browser,
        ):
            result = browser.fetch(f"{base}/{identifier}")
        scored = score(case, result, base)
        assert result["success"]
        assert result["url"].startswith(base)
        assert "Frame balance 42" in result["markdown"]
        assert not scored["missing_strings"]
        assert not scored["missing_actions"]
        assert not scored["leaked_strings"]


def test_cross_origin_frame_is_inaccessible_without_frame_text():
    for identifier in ("cross-frame-ssr", "cross-frame-csr"):
        case = _case(identifier)
        with (
            fixture_servers() as base,
            ExperimentalBrowser(
                NetworkPolicy(allow_networks=("127.0.0.1/32",))
            ) as browser,
        ):
            result = browser.fetch(f"{base}/{identifier}")
        scored = score(case, result, base)
        assert result["success"]
        assert result["url"].startswith(base)
        assert "Embedded content inaccessible: External report" in result["markdown"]
        assert not scored["leaked_strings"]
        assert not any(request["kind"] == "iframe" for request in browser.network)


def test_open_shadow_content_is_visible_and_hidden_content_is_excluded():
    for identifier in ("shadow-ssr", "shadow-csr"):
        case = _case(identifier)
        with (
            fixture_servers() as base,
            ExperimentalBrowser(
                NetworkPolicy(allow_networks=("127.0.0.1/32",))
            ) as browser,
        ):
            result = browser.fetch(f"{base}/{identifier}")
        scored = score(case, result, base)
        assert result["success"]
        assert not scored["missing_strings"]
        assert not scored["missing_actions"]
        assert not scored["leaked_strings"]
