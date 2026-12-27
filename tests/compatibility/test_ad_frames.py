"""Dated Fidelity amendment. The original held-out oracle remains frozen."""

import json
import sys
from pathlib import Path
from threading import Event

import pytest

from aerobrowse.engine import AeroBrowser
from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import HELD_OUT, fixture_servers
from benchmarks.head_to_head.scoring import evaluate

AMENDMENT = Path(__file__).with_name("ad_frames_2026-12-13.json")


def article():
    return next(c for c in json.loads(HELD_OUT.read_bytes()) if c["id"] == "article-ad")


def expected(origin):
    rule = json.loads(AMENDMENT.read_bytes())[origin]
    return {
        **rule,
        "must_appear": article()["must_appear"] + rule["must_appear"],
        "actions": [],
    }


def test_frame_oracle_distinguishes_a_missing_notice_and_leaked_text():
    base = "http://127.0.0.1:9000"
    page = {"success": True, "markdown": " ".join(article()["must_appear"])}
    for origin in ("cross", "same"):
        case = expected(origin)
        assert evaluate(case, base, "B", page)["missing_strings"]
        valid = {**page, "markdown": " ".join(case["must_appear"])}
        assert not evaluate(case, base, "B", valid)["missing_strings"]
        bad = {**valid, "title": "Sponsor copy" if origin == "cross" else "HIDDEN_AD"}
        assert evaluate(case, base, "B", bad)["leaked_strings"] == [bad["title"]]
    assert article()["must_not_appear"] == ["Sponsor copy"]


@pytest.mark.browser
@pytest.mark.skipif(sys.platform != "linux", reason="isolated Linux Chromium")
@pytest.mark.parametrize("origin", ["cross", "same"])
def test_visible_ad_frame_by_origin(origin):
    child = "<p>Sponsor copy</p><p hidden>HIDDEN_AD</p>"
    served = Event()

    class ForeignPages(dict):
        def __getitem__(self, path):
            content = super().__getitem__(path)
            served.set()
            return content

    with fixture_servers(ForeignPages({"/sponsor": child})) as foreign:
        src = foreign + "/sponsor" if origin == "cross" else "/sponsor"
        html = article()["html"].replace('src="/sponsor"', f'src="{src}"')
        with (
            fixture_servers({"/article-ad": html, "/sponsor": child}) as base,
            AeroBrowser(
                default_mode="fidelity",
                policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
            ) as browser,
        ):
            assert base != foreign
            result = browser.fetch(base + "/article-ad")
            assert result["success"], result
            metrics = evaluate(expected(origin), base, "B", result)
            print(
                json.dumps(
                    {
                        "origin": origin,
                        "src": src,
                        "markdown": result["markdown"],
                        "metrics": metrics,
                    },
                    ensure_ascii=False,
                )
            )
            assert not metrics["missing_strings"] and not metrics["leaked_strings"]
            assert not metrics["extra_actions"]
            raw = json.dumps(result, ensure_ascii=False)
            assert "HIDDEN_AD" not in raw
            if origin == "cross":
                assert served.wait(timeout=5)
                assert "Sponsor copy" not in raw
            else:
                assert evaluate(article(), base, "B", result)["leaked_strings"] == [
                    "Sponsor copy"
                ]
