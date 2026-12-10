"""Integration check for the real tiktoken data and encoding implementation."""

import pytest


pytestmark = pytest.mark.live_tokenizer


def test_real_cl100k_measurement_matches_tiktoken():
    import tiktoken

    from aerobrowse import SemanticPruner

    source = "<h1>Hello 世界</h1>"
    result = SemanticPruner(tokenizer="cl100k_base").prune(source)
    encoding = tiktoken.get_encoding("cl100k_base")

    assert result["original_tokens"] == len(
        encoding.encode(source, disallowed_special=())
    )
    assert result["extracted_tokens"] == len(
        encoding.encode(result["markdown"], disallowed_special=())
    )
    assert result["tokenizer"]["name"] == "cl100k_base"
