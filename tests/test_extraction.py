"""Bounded semantic extraction and live action metadata contract."""

import pytest

from aerobrowse import SemanticPruner
from aerobrowse.errors import AeroError


def test_iframe_and_table_relations_survive():
    result = SemanticPruner().prune(
        '<main><h2>العربية 中文</h2><iframe src="https://embed.example" title="Report"></iframe><table><tr><th id="h" scope="col">Total</th></tr><tr><td headers="h">₹42</td></tr></table></main>'
    )
    assert "Report" in result["markdown"]
    assert result["tables"][0]["rows"][1][0]["headers"] == ["h"]
    assert result["quality"]["embedded_content_inaccessible"] == 1


def test_safe_values_and_hidden_elements():
    result = SemanticPruner().prune(
        '<input type="password" value="SECRET"><input hidden value="HIDDEN"><input type="hidden" value="TOKEN"><button disabled>Stop</button>'
    )
    assert "SECRET" not in str(result)
    assert "HIDDEN" not in str(result)
    assert "TOKEN" not in str(result)
    assert all(a["input_type"] != "hidden" for a in result["actions"])
    assert all(not a["executable"] for a in result["actions"])


def test_token_metrics_are_not_character_estimates():
    result = SemanticPruner().prune("<h1>Hello 世界</h1>")
    import tiktoken

    assert result["original_tokens"] == len(
        tiktoken.get_encoding("cl100k_base").encode("<h1>Hello 世界</h1>")
    )
    assert result["tokenizer"]["name"] == "cl100k_base"
    assert result["tokenizer"]["version"]
    assert result["reduction_pct"] == result["token_reduction_pct"]


def test_deep_html_fails_explicitly():
    with pytest.raises(AeroError) as error:
        SemanticPruner().prune("<div>" * 200 + "text" + "</div>" * 200)
    assert error.value.code == "HTML_LIMIT_EXCEEDED"


def test_live_actions_preserve_exact_output_measurement():
    from aerobrowse.tokens import measure_output

    actions = [{"id": "live:1", "label": "Hydrated control", "executable": True}]
    result = SemanticPruner().prune(
        "<h1>Hello 世界</h1><button>Static fallback</button>", live_actions=actions
    )
    assert result["actions"] == actions
    assert "Static fallback" in result["markdown"]
    assert result["serialized_output"] == measure_output(result)["serialized_output"]


def test_worker_defers_output_count_until_final_envelope(site):
    from aerobrowse.engine import AeroBrowser
    from aerobrowse.runtime import _execute
    from aerobrowse.security import NetworkPolicy
    from aerobrowse.tokens import measure_output

    browser = AeroBrowser(policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)))
    try:
        result = _execute(browser, "navigate", [site], {"compact": True}, False)
        assert result["success"] and "serialized_output" not in result
        result.update(session_id="owned", request_id="request")
        measured = measure_output(result)
        assert measured["serialized_output"]["tokens"] > 0
        assert measured["serialized_output"]["bytes"] > 0
    finally:
        browser.close()
