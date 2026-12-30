"""Tokenizer metrics; never substitute character division after tokenizer failure."""

import base64
import gzip
import hashlib
import json
import logging
import threading
from collections.abc import Mapping
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from functools import lru_cache
from importlib.resources import files
from typing import Any

from aerobrowse.errors import AeroError

_defer_output = ContextVar("aero_defer_output_measurement", default=False)
_indexed_worker = ContextVar("aero_indexed_worker", default=False)


@contextmanager
def indexed_worker():
    """Use the bounded indexed tokenizer path for short worker measurements."""
    token = _indexed_worker.set(True)
    try:
        yield
    finally:
        _indexed_worker.reset(token)


@contextmanager
def defer_output_measurement():
    """Let the owning SDK/session measure once after its response envelope is complete."""
    token = _defer_output.set(True)
    try:
        yield
    finally:
        _defer_output.reset(token)


def _load_encoding(name: str) -> Any:
    if name not in {"cl100k_base", "o200k_base", "p50k_base"}:
        raise AeroError("TOKENIZER_ERROR", "Unsupported tokenizer")
    try:
        import tiktoken

        root = files("aerobrowse").joinpath("token_data")
        manifest = json.loads(
            root.joinpath("manifest.json").read_text(encoding="utf-8")
        )[name]
        compressed = root.joinpath(name + ".tiktoken.gz").read_bytes()
        if hashlib.sha256(compressed).hexdigest() != manifest["sha256"]:
            raise AeroError("TOKENIZER_ERROR", "Bundled tokenizer checksum failed")
        data = gzip.decompress(compressed)
        if hashlib.sha256(data).hexdigest() != manifest["raw_sha256"]:
            raise AeroError("TOKENIZER_ERROR", "Bundled tokenizer checksum failed")
        ranks = {
            base64.b64decode(token, validate=True): int(rank)
            for line in data.splitlines()
            if line
            for token, rank in [line.split()]
        }
        if len(ranks) != manifest["tokens"]:
            raise AeroError("TOKENIZER_ERROR", "Bundled tokenizer is incomplete")
        return tiktoken.Encoding(
            name=name,
            pat_str=manifest["pat_str"],
            mergeable_ranks=ranks,
            special_tokens=manifest["special_tokens"],
        )
    except Exception as exc:
        raise AeroError(
            "TOKENIZER_ERROR", "Tokenizer could not be initialized"
        ) from exc


class _Encodings:
    """Serialize cache misses, including a race between warmup and real use."""

    def __init__(self) -> None:
        self._load = lru_cache(maxsize=4)(_load_encoding)
        self.cache_info = self._load.cache_info
        self._lock = threading.Lock()
        self._started = False
        self._indexed: Any | None = None
        self._indexed_failed = False

    def __call__(self, name: str) -> Any:
        if _indexed_worker.get() and name == "cl100k_base":
            with self._lock:
                if self._indexed is None and not self._indexed_failed:
                    try:
                        from aerobrowse.indexed_tokens import IndexedEncoding

                        self._indexed = IndexedEncoding(lambda: self._load(name))
                    except Exception:  # noqa: BLE001 - tokenizer data is an optional worker optimization
                        self._indexed_failed = True
                        logging.getLogger(__name__).warning(
                            "Tokenizer index unavailable or invalid, using full encoder"
                        )
                if self._indexed is not None:
                    return self._indexed
        with self._lock:
            encoder = self._load(name)
            if name == "cl100k_base":
                self._started = True
            return encoder

    def cache_clear(self) -> None:
        with self._lock:
            self._load.cache_clear()
            self._started = False
            self._indexed = None
            self._indexed_failed = False

    def _warm(self) -> None:
        # Only successful loads are cached. Real use retries and reports errors.
        with suppress(Exception):
            self("cl100k_base")

    def prewarm(self, *, for_extraction: bool = False) -> None:
        # The parent measures deferred output. Rust already counts its own page
        # tokens, so only Python extraction needs a second encoder in the worker.
        if not for_extraction and _defer_output.get():
            return
        # Never wait for vocabulary I/O on the request or event-loop thread.
        if not self._lock.acquire(blocking=False):
            return
        try:
            if not self._started:
                with suppress(Exception):
                    threading.Thread(
                        target=self._warm, name="aero-tokenizer", daemon=True
                    ).start()
                    self._started = True
        finally:
            self._lock.release()


encoding = _Encodings()
prewarm = encoding.prewarm


def version(package: str) -> str:
    from importlib.metadata import version as installed_version

    return installed_version(package)


@lru_cache(maxsize=1)
def _tokenizer_version() -> str:
    return version("tiktoken")


def measure(
    original: str, extracted: str, tokenizer: str = "cl100k_base"
) -> dict[str, Any]:
    try:
        enc = encoding(tokenizer)
        before = len(enc.encode(original, disallowed_special=()))
        after = len(enc.encode(extracted, disallowed_special=()))
        reduction = round((1 - after / before) * 100, 2) if before else 0.0
        return {
            "original_tokens": before,
            "extracted_tokens": after,
            "token_reduction_pct": reduction,
            "reduction_pct": reduction,
            "tokenizer": {
                "library": "tiktoken",
                "version": _tokenizer_version(),
                "name": tokenizer,
            },
        }
    except AeroError:
        raise
    except Exception as exc:
        raise AeroError("TOKENIZER_ERROR", "Token measurement failed") from exc


def finish_response(
    result: dict[str, Any], request_id: str, session_id: str
) -> dict[str, Any]:
    """Fail closed even when the final measurement fails in the parent."""
    result.update(request_id=request_id, session_id=session_id)
    try:
        result.update(measure_output(result))
    except AeroError as exc:
        # Do not retry the failing tokenizer to measure the error itself.
        return {**exc.result(), "request_id": request_id, "session_id": session_id}
    return result


def measure_output(output: Mapping[str, Any]) -> dict[str, Any]:
    """Measure canonical JSON, excluding only this measurement to avoid recursion.

    Call again after adding envelope fields or replacing live actions. This reports
    content serialization cost, not MCP framing or a model's chat-template overhead.
    Existing extracted_tokens remains the Markdown-only metric for compatibility.
    """
    if _defer_output.get():
        return {}
    try:
        serialized = json.dumps(
            {key: value for key, value in output.items() if key != "serialized_output"},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise AeroError(
            "OUTPUT_SERIALIZATION_ERROR", "Snapshot cannot be serialized as JSON"
        ) from exc
    tokenizer = output.get("tokenizer", {}).get("name", "cl100k_base")
    try:
        count = len(encoding(tokenizer).encode(serialized, disallowed_special=()))
        before = output.get("original_tokens", 0)
        return {
            "serialized_output": {
                "tokens": count,
                "bytes": len(serialized.encode("utf-8")),
                "reduction_pct": round((1 - count / before) * 100, 2)
                if before
                else 0.0,
                "serialization": "json;ensure_ascii=false;sort_keys=true;compact=true",
                "excluded_fields": ["serialized_output"],
            }
        }
    except AeroError:
        raise
    except Exception as exc:
        raise AeroError("TOKENIZER_ERROR", "Token measurement failed") from exc
