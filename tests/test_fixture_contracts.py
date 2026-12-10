"""Content-retention contracts for every controlled benchmark fixture."""
import pytest

from aerobrowse.pruner import SemanticPruner
from benchmarks.controlled import CASES, EXPECTED


@pytest.mark.parametrize("fixture_name", sorted(CASES))
def test_controlled_fixture_retains_required_content(fixture_name: str) -> None:
    result = SemanticPruner().prune(
        CASES[fixture_name], base_url="https://fixture.invalid"
    )
    markdown = result["markdown"]
    missing = [marker for marker in EXPECTED[fixture_name] if marker not in markdown]
    assert not missing, (
        f"{fixture_name} lost required markers: {missing}; "
        f"quality={result['quality']}"
    )


def test_controlled_fixtures_cover_distinct_workloads() -> None:
    assert {
        "documentation",
        "ecommerce",
        "news",
        "dashboard",
        "search",
        "long_article",
        "complex_table",
        "form",
    } <= CASES.keys()
