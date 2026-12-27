"""Keep Phase 3 equality checks sensitive to content and measured token errors."""

import importlib.util
from copy import deepcopy
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def harness():
    path = Path(__file__).resolve().parents[1] / "evidence/cold-start/equivalence.py"
    spec = importlib.util.spec_from_file_location("cold_equivalence", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def encoder(harness):
    return harness.encoder()


@pytest.fixture
def page(harness, encoder):
    markdown = "# Inventory\nBalance 42"
    extracted = len(encoder.encode(markdown, disallowed_special=()))
    result = {
        "success": True,
        "markdown": markdown,
        "session_id": "a" * 32,
        "tab_id": "b" * 32,
        "generation": "c" * 32,
        "elapsed_ms": 1.2,
        "original_tokens": 500,
        "extracted_tokens": extracted,
        "reduction_pct": round((1 - extracted / 500) * 100, 2),
        "token_reduction_pct": round((1 - extracted / 500) * 100, 2),
        "tokenizer": {
            "library": "tiktoken",
            "version": "reference",
            "name": "cl100k_base",
        },
        "quality": {"node_count": 12},
        "actions": [
            {
                "id": "c" * 32 + ":0",
                "generation": "c" * 32,
                "label": "Report",
                "href": "http://127.0.0.1/report",
            }
        ],
        "tables": [],
    }
    tokens, size = harness.count(encoder, result)
    result["serialized_output"] = {
        "tokens": tokens,
        "bytes": size,
        "reduction_pct": round((1 - tokens / 500) * 100, 2),
        "serialization": "json;ensure_ascii=false;sort_keys=true;compact=true",
        "excluded_fields": ["serialized_output"],
    }
    return result


def test_raw_token_audit_accepts_exact_counts(harness, encoder, page):
    harness.audit_page(page, encoder)


@pytest.mark.parametrize("field", ["tokens", "bytes", "reduction_pct"])
def test_raw_token_audit_rejects_forged_serialized_metrics(
    harness, encoder, page, field
):
    page["serialized_output"][field] += 1
    with pytest.raises(AssertionError):
        harness.audit_page(page, encoder)


def test_raw_token_audit_rejects_estimated_markdown_count(harness, encoder, page):
    page["extracted_tokens"] += 1
    tokens, size = harness.count(encoder, page)
    page["serialized_output"].update(
        tokens=tokens,
        bytes=size,
        reduction_pct=round((1 - tokens / 500) * 100, 2),
    )
    with pytest.raises(AssertionError):
        harness.audit_page(page, encoder)


def test_equality_ignores_only_ephemeral_values(harness, encoder, page):
    other = deepcopy(page)
    other.update(session_id="d" * 32, tab_id="e" * 32, generation="f" * 32)
    other["elapsed_ms"] = 4.5
    other["actions"][0].update(id="f" * 32 + ":0", generation="f" * 32)
    original = deepcopy(page)
    assert harness.normalized(page, encoder) == harness.normalized(other, encoder)
    assert page == original
    for field, value in (
        ("markdown", "Balance 43"),
        ("extracted_tokens", 100),
        ("original_tokens", 501),
        ("actions", [{**other["actions"][0], "href": "/changed"}]),
        ("tables", [{"rows": [[{"text": "secret"}]]}]),
    ):
        changed = {**other, field: value}
        assert harness.normalized(page, encoder) != harness.normalized(changed, encoder)


def test_static_action_ordinals_and_null_generation_are_preserved(
    harness, encoder, page
):
    page["actions"][0].update(id="1", generation=None)
    normalized = harness.normalized(page, encoder)
    assert normalized["actions"][0]["id"] == "1"
    assert normalized["actions"][0]["generation"] is None
    other = deepcopy(page)
    other["actions"][0]["id"] = "2"
    assert harness.normalized(other, encoder) != normalized


@pytest.mark.parametrize("field", ["library", "version", "name"])
def test_equality_retains_tokenizer_metadata(harness, encoder, page, field):
    other = deepcopy(page)
    other["tokenizer"][field] += "-changed"
    assert harness.normalized(other, encoder) != harness.normalized(page, encoder)


def test_equality_retains_quality_node_count(harness, encoder, page):
    other = deepcopy(page)
    other["quality"]["node_count"] += 1
    assert harness.normalized(other, encoder) != harness.normalized(page, encoder)
