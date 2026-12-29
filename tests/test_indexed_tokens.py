import shutil
from pathlib import Path

import pytest

from aerobrowse import indexed_tokens, tokens


@pytest.fixture(scope="module")
def full_encoder():
    return tokens._load_encoding("cl100k_base")


def test_index_matches_full_token_ids_for_unicode_and_special_text(full_encoder):
    encoder = indexed_tokens.IndexedEncoding(lambda: full_encoder)
    samples = (
        "AeroBrowse exact token IDs",
        "naive cafe\u0301 and a\u0301",
        "مرحبا 世界 日本語 한국어",
        "भारत में परीक्षण",
        "🌏🪁👨‍👩‍👧‍👦",
        "<|endoftext|> <|fim_prefix|> <|fim_suffix|>",
        "<div title='x'>hello &amp; goodbye</div>",
        "line one\r\n\tline two",
    )
    for text in samples:
        assert encoder.encode(text, disallowed_special=()) == full_encoder.encode(
            text, disallowed_special=()
        )
    assert encoder._full is None


def test_special_token_policy_uses_full_encoder(full_encoder):
    calls = []
    encoder = indexed_tokens.IndexedEncoding(
        lambda: calls.append("cl100k_base") or full_encoder
    )
    marker = "<|endoftext|>"

    assert encoder.encode(marker, disallowed_special=()) == full_encoder.encode(
        marker, disallowed_special=()
    )
    with pytest.raises(ValueError):
        encoder.encode(marker, disallowed_special=(marker,))
    assert calls == ["cl100k_base"]


def test_large_input_falls_back_to_full_encoder(full_encoder):
    calls = []
    encoder = indexed_tokens.IndexedEncoding(
        lambda: calls.append("cl100k_base") or full_encoder
    )
    text = "界" * 4097

    assert len(text.encode("utf-8")) > 8192
    assert encoder.encode(text, disallowed_special=()) == full_encoder.encode(
        text, disallowed_special=()
    )
    assert calls == ["cl100k_base"]


def test_corrupted_index_is_rejected(tmp_path, monkeypatch):
    package = tmp_path / "aerobrowse"
    token_data = package / "token_data"
    token_data.mkdir(parents=True)
    source = Path(tokens.__file__).parent
    for name in ("vocabulary.json", "token_data/manifest.json"):
        shutil.copyfile(source / name, package / name)
    blob = bytearray((source / "vocabulary.bin").read_bytes())
    blob[100] ^= 1
    (package / "vocabulary.bin").write_bytes(blob)
    monkeypatch.setattr(indexed_tokens, "files", lambda _: package)

    with pytest.raises(ValueError, match="tokenizer index integrity failed"):
        indexed_tokens.IndexedEncoding(lambda: None)


def test_failed_index_read_falls_back_to_full_encoder(full_encoder, monkeypatch):
    def failed_read(_):
        raise OSError("index unavailable")

    monkeypatch.setattr(indexed_tokens, "files", failed_read)
    tokens.encoding.cache_clear()
    try:
        with tokens.indexed_worker():
            encoder = tokens.encoding("cl100k_base")
            assert not isinstance(encoder, indexed_tokens.IndexedEncoding)
            text = "Unicode fallback: café 世界"
            assert encoder.encode(text, disallowed_special=()) == full_encoder.encode(
                text, disallowed_special=()
            )
    finally:
        tokens.encoding.cache_clear()


@pytest.mark.parametrize("fault", ["crlf", "unreadable"])
def test_unavailable_index_warns_once_without_exposing_details(
    tmp_path, monkeypatch, caplog, full_encoder, fault
):
    if fault == "crlf":
        source = Path(tokens.__file__).with_name("vocabulary.json").read_bytes()
        assert b"\r" not in source
        (tmp_path / "vocabulary.json").write_bytes(source.replace(b"\n", b"\r\n"))
        monkeypatch.setattr(indexed_tokens, "files", lambda _: tmp_path)
    else:

        def inaccessible(_):
            raise OSError("private resource path")

        monkeypatch.setattr(indexed_tokens, "files", inaccessible)
    encodings = tokens._Encodings()
    with tokens.indexed_worker():
        for _ in range(2):
            encoder = encodings("cl100k_base")
            assert encoder.encode("café 世界") == full_encoder.encode("café 世界")
    warnings = [r for r in caplog.records if r.name == "aerobrowse.tokens"]
    assert len(warnings) == 1 and warnings[0].levelname == "WARNING"
    assert "full encoder" in warnings[0].getMessage()
    assert "private resource path" not in caplog.text
    assert str(tmp_path) not in caplog.text
