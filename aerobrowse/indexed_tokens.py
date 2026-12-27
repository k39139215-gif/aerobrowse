"""Bounded, integrity-checked cl100k token counting for worker measurements."""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Callable
from importlib.resources import files
from typing import Any

_NAME = "cl100k_base"
_MAX_INDEXED_BYTES = 8192
_CACHE_SIZE = 4
_INDEX_SHA256 = "343070fdcdce41dfb433c552c4eaee1310a1130e1186d72299c1ba1b9e4c0bd3"
_METADATA_SHA256 = "2e51632b73af7f14bb846d5b1c72082fda82ed7c0f3706c910da8587345268ec"
_MANIFEST_SHA256 = "84c06663692b556b35624b0b9c722f5fa2d003a11c62a66f9aef141d157e8e29"
_EXPECTED_BYTES = 4_374_552
_EXPECTED_TOKENS = 100_256
_EXPECTED_NODES = 216_750


class IndexedEncoding:
    """A cl100k encoder that builds a small exact vocabulary for short inputs."""

    def __init__(self, full_loader: Callable[[], Any]) -> None:
        self._full_loader = full_loader
        self._full: Any | None = None
        self._cache: dict[bytes, Any] = {}
        self._config, self._index = self._load_index()
        first = self._index[5]
        self._single = {
            bytes((byte,)): self._index[3 * (first + byte) + 1] - 1
            for byte in range(256)
        }

    @staticmethod
    def _load_index() -> tuple[dict[str, Any], memoryview]:
        if sys.byteorder != "little":
            raise ValueError("indexed tokenizer requires little-endian host")
        root = files("aerobrowse")
        metadata_bytes = root.joinpath("vocabulary.json").read_bytes()
        if hashlib.sha256(metadata_bytes).hexdigest() != _METADATA_SHA256:
            raise ValueError("tokenizer index metadata integrity failed")
        metadata = json.loads(metadata_bytes)
        blob = root.joinpath("vocabulary.bin").read_bytes()
        if (
            len(blob) != _EXPECTED_BYTES
            or hashlib.sha256(blob).hexdigest() != _INDEX_SHA256
        ):
            raise ValueError("tokenizer index integrity failed")
        if metadata.get("sha256") != _INDEX_SHA256:
            raise ValueError("tokenizer index metadata mismatch")
        if (
            metadata.get("tokens") != _EXPECTED_TOKENS
            or metadata.get("nodes") != _EXPECTED_NODES
        ):
            raise ValueError("tokenizer index dimensions mismatch")
        manifest = root.joinpath("token_data", "manifest.json").read_bytes()
        normalized_manifest = manifest.replace(b"\r\n", b"\n")
        if hashlib.sha256(normalized_manifest).hexdigest() != _MANIFEST_SHA256:
            raise ValueError("tokenizer manifest integrity failed")
        if metadata.get("manifest") != _MANIFEST_SHA256:
            raise ValueError("tokenizer index manifest mismatch")
        config = json.loads(normalized_manifest).get(_NAME)
        if (
            not isinstance(config, dict)
            or not config.get("pat_str")
            or not config.get("special_tokens")
        ):
            raise ValueError("tokenizer manifest entry missing")
        if len(blob) % 4:
            raise ValueError("tokenizer index alignment failed")
        return config, memoryview(blob).cast("I")

    def _full_encoding(self) -> Any:
        if self._full is None:
            self._full = self._full_loader()
        return self._full

    @staticmethod
    def _utf8(text: str) -> bytes:
        try:
            return text.encode("utf-8")
        except UnicodeEncodeError:
            return (
                text.encode("utf-16", "surrogatepass")
                .decode("utf-16", "replace")
                .encode("utf-8")
            )

    def encode(
        self, text: str, *, disallowed_special: tuple[str, ...] = ()
    ) -> list[int]:
        if disallowed_special != ():
            return self._full_encoding().encode(
                text, disallowed_special=disallowed_special
            )
        buf = self._utf8(text)
        if len(buf) > _MAX_INDEXED_BYTES:
            return self._full_encoding().encode(text, disallowed_special=())
        key = hashlib.sha256(buf).digest()
        encoding = self._cache.get(key)
        if encoding is None:
            if len(self._cache) >= _CACHE_SIZE:
                self._cache.pop(next(iter(self._cache)))
            encoding = self._build_encoding(buf)
            self._cache[key] = encoding
        return encoding.encode(text, disallowed_special=())

    def _build_encoding(self, buf: bytes) -> Any:
        import tiktoken

        trie = self._index
        ranks = self._single.copy()
        first = trie[5]
        size = len(buf)
        for begin, byte in enumerate(buf):
            state = first + byte
            pos = begin + 1
            while pos < size:
                base = trie[state * 3 + 2]
                if not base:
                    break
                nxt = base + buf[pos]
                if trie[nxt * 3] != state:
                    break
                pos += 1
                rank = trie[nxt * 3 + 1]
                if rank:
                    ranks[buf[begin:pos]] = rank - 1
                state = nxt
        return tiktoken.Encoding(
            _NAME,
            pat_str=self._config["pat_str"],
            mergeable_ranks=ranks,
            special_tokens=self._config["special_tokens"],
        )


__all__ = ["IndexedEncoding"]
