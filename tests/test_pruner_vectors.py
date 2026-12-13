"""The identical checked-in corpus is consumed by Rust unit tests."""

import json
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from aerobrowse.pruner import SemanticPruner
from aerobrowse.turbo import TurboEngine

CASES = json.loads((Path(__file__).parent / "vectors/pruner_cases.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_shared_pruner_vector(case):
    soup = BeautifulSoup(case["html"], "html.parser")
    assert TurboEngine()._detect_spa_fallback(soup) == case["needs_fidelity"]
    result = SemanticPruner()._prune(soup, case["html"], case["base_url"])
    assert result.get("static_incomplete_reasons") == case["static_incomplete_reasons"]
    assert result["needs_fidelity"] is case["needs_fidelity"]
    actions = [
        {
            "label": action["label"],
            "href": action["href"]
            if action["href"].startswith(("http://", "https://"))
            else None,
        }
        for action in result["actions"]
    ]
    assert actions == case["actions"]
    for secret in case["absent"]:
        assert secret not in json.dumps(result, ensure_ascii=False)
    if "markdown" in case:
        assert result["markdown"] == case["markdown"]
