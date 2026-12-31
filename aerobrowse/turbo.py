"""Bounded static retrieval through a DNS-pinned network transport."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from contextlib import suppress
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aerobrowse.errors import AeroError
from aerobrowse.security import Limits, NetworkPolicy, SafeTransport
from aerobrowse.tokens import measure_output, prewarm

_NATIVE_TURBO_FLAG = "AEROBROWSE_EXPERIMENTAL_NATIVE_TURBO"

if TYPE_CHECKING:
    from bs4 import BeautifulSoup

    from aerobrowse.pruner import SemanticPruner


def _decode_html(body: bytes, content_type: str) -> str:
    """Use web charset labels only. A BOM overrides the HTTP fallback."""
    from email.message import Message

    import webencodings

    mime = content_type.partition(";")[0].strip().lower()
    if mime and not (
        mime.startswith("text/")
        or mime in {"application/json", "application/xml", "application/javascript"}
        or (mime.startswith("application/") and mime.endswith(("+json", "+xml")))
    ):
        raise AeroError("UNSUPPORTED_CONTENT_TYPE", "Expected a text document")
    header = Message()
    header["Content-Type"] = content_type
    charset = header.get_content_charset() or "utf-8"
    encoding = webencodings.lookup(charset) or webencodings.UTF8
    text = webencodings.decode(body, encoding)[0]
    # Inspect decoded text so legitimate UTF-16 documents are not mistaken for binary.
    if text.startswith("%PDF-") or "\x00" in text:
        raise AeroError("UNSUPPORTED_CONTENT_TYPE", "Expected a text document")
    return text


def find_rust_binary() -> str | None:
    configured = os.environ.get("AEROBROWSE_RUST_TURBO_BINARY")
    candidates = [Path(configured)] if configured else []
    candidates.append(
        Path(__file__).resolve().parents[1]
        / "rust_core"
        / "target"
        / "release"
        / "aerobrowse"
    )
    for candidate in candidates:
        if candidate and candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


class RustTurboWorker:
    """Persistent newline-delimited Rust Turbo session."""

    def __init__(
        self,
        binary: str,
        allow_networks: tuple[str, ...] = (),
        *,
        timeout: float = 25.0,
    ) -> None:
        self.timeout = timeout
        env = {
            key: value
            for key, value in os.environ.items()
            if key
            in {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL"}
        }
        if "HOME" in os.environ:
            env["HOME"] = os.environ["HOME"]
        if allow_networks:
            env["AEROBROWSE_ALLOW_NETWORKS"] = ",".join(allow_networks)
        self.process = subprocess.Popen(
            [binary, "turbo-session"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        self._lock = threading.Lock()

    def fetch(self, url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
        if self.process.stdin is None or self.process.stdout is None:
            raise OSError("Rust Turbo worker pipes unavailable")
        frame = (
            json.dumps({"url": url, "headers": headers}, ensure_ascii=False).encode()
            + b"\n"
        )
        expired = threading.Event()

        def abort() -> None:
            expired.set()
            # Closing a buffered stream can wait for a blocked read/write lock.
            # Kill the child first so both ends of the exchange unblock.
            with suppress(ProcessLookupError):
                self.process.kill()

        with self._lock:
            watchdog = threading.Timer(self.timeout, abort)
            watchdog.daemon = True
            watchdog.start()
            try:
                self.process.stdin.write(frame)
                self.process.stdin.flush()
                line = self.process.stdout.readline()
            except OSError:
                if not expired.is_set():
                    raise
                line = b""
            finally:
                watchdog.cancel()
                watchdog.join()
            if expired.is_set():
                self.close()
                raise TimeoutError("Rust Turbo worker deadline exceeded")
        if not line:
            raise OSError("Rust Turbo worker exited")
        return json.loads(line)

    def close(self) -> None:
        process = self.process
        if process.stdin is not None:
            with suppress(BrokenPipeError):
                process.stdin.close()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        if process.stdout is not None:
            process.stdout.close()


class NativeTurboWorker:
    """Opt-in in-process wrapper around the Rust Turbo session."""

    def __init__(self, allow_networks: tuple[str, ...] = ()) -> None:
        from aerobrowse._native import NativeTurbo

        self._engine = NativeTurbo(list(allow_networks))

    def fetch(self, url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
        if self._engine is None:
            raise RuntimeError("Native Turbo worker is closed")
        return json.loads(self._engine.fetch_json(url, headers or {}))

    def close(self) -> None:
        self._engine = None


def _rust_result(envelope: dict[str, Any]) -> dict[str, Any]:
    if not envelope.get("success"):
        return envelope
    value = envelope.get("result", {})
    pruned = dict(value.get("pruned", {}))
    actions: list[dict[str, Any]] = []
    for action in pruned.get("actions", []):
        action = dict(action)
        label = str(action.get("label", ""))
        raw_href = action.get("href") or ""
        href = raw_href
        if raw_href:
            try:
                from urllib.parse import urlsplit, urlunsplit

                parts = urlsplit(raw_href)
                href = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
            except ValueError:
                href = ""
        actions.append(
            {
                "id": str(action.get("id", len(actions) + 1)),
                "tag": action.get("tag", ""),
                "element_type": action.get("tag", ""),
                "label": label,
                "accessible_name": label,
                "role": action.get("role") or "",
                "input_type": action.get("input_type") or "",
                "value": None,
                "disabled": bool(action.get("disabled", False)),
                "visible": None,
                "generation": None,
                "href": href,
                "name": action.get("name") or "",
                "attributes": {
                    **action.get("attributes", {}),
                    "required": bool(action.get("required", False)),
                    "readonly": bool(action.get("readonly", False)),
                },
                "executable": False,
            }
        )
    tokenizer = pruned.get("tokenizer")
    if isinstance(tokenizer, str):
        library, _, version_and_name = tokenizer.partition("/")
        version, _, name = version_and_name.partition(":")
        pruned["tokenizer"] = {
            "library": library,
            "version": version,
            "name": name or "cl100k_base",
        }
    pruned["actions"] = actions
    pruned.setdefault("document", {"language": "", "direction": ""})
    pruned.setdefault("landmarks", [])
    pruned.setdefault("language_regions", [])
    pruned.setdefault(
        "quality",
        {
            "node_count": 0,
            "empty_content": not bool(pruned.get("markdown")),
            "embedded_content_inaccessible": 0,
            "visibility_verified": False,
            "missing_content_indicators": [],
        },
    )
    pruned.pop("limitations", None)
    status_code = value.get("status_code", 0)
    result = {
        **pruned,
        "success": status_code < 400,
        "status_code": status_code,
        "url": value.get("url"),
        "needs_fidelity": value.get("needs_fidelity", False),
        "elapsed_ms": value.get("elapsed_ms", 0),
    }
    result["reduction_pct"] = pruned.get("token_reduction_pct")
    # Preserve the public engine label while the backend remains observable on
    # TurboEngine.backend for diagnostics and benchmarks.
    result["engine"] = "turbo"
    return result


class TurboEngine:
    def __init__(self, timeout: int = 12, *, policy: NetworkPolicy | None = None):
        self.policy = policy or NetworkPolicy(limits=Limits(timeout=timeout))
        self.backend = "python"
        self._rust: RustTurboWorker | None = None
        self._native: NativeTurboWorker | None = None
        native_requested = os.environ.get(_NATIVE_TURBO_FLAG) == "1"
        if native_requested:
            try:
                self._native = NativeTurboWorker(
                    tuple(str(network) for network in self.policy.allow_networks)
                )
            except (ImportError, OSError, RuntimeError, ValueError):
                self._native = None
            else:
                self.backend = "rust-native"
        binary = None if native_requested else find_rust_binary()
        if binary:
            try:
                self._rust = RustTurboWorker(
                    binary,
                    tuple(str(network) for network in self.policy.allow_networks),
                    timeout=self.policy.limits.timeout,
                )
                self.backend = "rust"
            except (OSError, ValueError):
                self._rust = None
                self.backend = "python"
        self.transport = SafeTransport(self.policy, keep_alive=True)

    @cached_property
    def pruner(self) -> SemanticPruner:
        from aerobrowse.pruner import SemanticPruner

        return SemanticPruner()

    def fetch(self, url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
        start = time.monotonic()
        prewarm(for_extraction=self._native is None and self._rust is None)
        if self._native is not None:
            try:
                result = _rust_result(self._native.fetch(url, headers))
                result.setdefault(
                    "elapsed_ms", round((time.monotonic() - start) * 1000, 2)
                )
                if result.get("success"):
                    result.update(measure_output(result))
                return result
            except (OSError, RuntimeError, ValueError, json.JSONDecodeError):
                return {
                    "success": False,
                    "error": {
                        "code": "RUST_NATIVE_FAILED",
                        "message": "In-process Rust Turbo did not return a valid response",
                    },
                    "markdown": "",
                    "actions": [],
                    "title": "",
                    "original_chars": 0,
                    "pruned_chars": 0,
                    "reduction_pct": None,
                    "engine": "turbo-rust-native",
                    "needs_fidelity": False,
                    "status_code": 0,
                    "elapsed_ms": round((time.monotonic() - start) * 1000, 2),
                }
        worker = self._rust
        if worker is not None:
            try:
                result = _rust_result(worker.fetch(url, headers))
                if not result.get("success"):
                    result.setdefault("engine", "turbo-rust")
                    result.setdefault("needs_fidelity", False)
                    result.setdefault("status_code", 0)
                result.setdefault(
                    "elapsed_ms", round((time.monotonic() - start) * 1000, 2)
                )
                if result.get("success"):
                    result.update(measure_output(result))
                return result
            except AeroError as exc:
                if exc.code == "TOKENIZER_ERROR":
                    return {
                        **exc.result(),
                        "engine": "turbo-rust",
                        "needs_fidelity": False,
                    }
                raise
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                worker.close()
                self._rust = None
                self.backend = "python"
                if isinstance(exc, TimeoutError):
                    return {
                        **AeroError("TIMEOUT", "Rust Turbo worker timed out").result(),
                        "engine": "turbo-rust",
                        "needs_fidelity": False,
                        "status_code": 0,
                        "elapsed_ms": round((time.monotonic() - start) * 1000, 2),
                    }
                return {
                    "success": False,
                    "error": {
                        "code": "RUST_WORKER_FAILED",
                        "message": "Rust Turbo worker did not return a valid response",
                    },
                    "markdown": "",
                    "actions": [],
                    "title": "",
                    "original_chars": 0,
                    "pruned_chars": 0,
                    "reduction_pct": None,
                    "engine": "turbo-rust",
                    "needs_fidelity": False,
                    "status_code": 0,
                    "elapsed_ms": round((time.monotonic() - start) * 1000, 2),
                }
        try:
            response = self.transport.request(url, headers=headers)
            from bs4 import BeautifulSoup

            if len(response.body) > self.pruner.limits.response_bytes:
                raise AeroError("HTML_TOO_LARGE", "HTML exceeds parser byte limit")
            html = _decode_html(response.body, response.headers.get("content-type", ""))
            if len(html.encode("utf-8")) > self.pruner.limits.response_bytes:
                raise AeroError(
                    "HTML_TOO_LARGE", "Decoded HTML exceeds parser byte limit"
                )
            soup = BeautifulSoup(html, "html.parser")
            result = self.pruner._prune(soup, html, response.url)
            result.update(
                success=response.status < 400,
                status_code=response.status,
                url=response.url,
                engine="turbo",
            )
            for action in result["actions"]:
                action["executable"] = False
            if response.status >= 400:
                result["error"] = {
                    "code": "HTTP_ERROR",
                    "message": "Server returned an error status",
                }
        except AeroError as exc:
            result = exc.result()
            result.update(engine="turbo", needs_fidelity=False, status_code=0)
        result["elapsed_ms"] = round((time.monotonic() - start) * 1000, 2)
        return result

    def _detect_spa_fallback(self, html: str | BeautifulSoup) -> bool:
        from bs4 import BeautifulSoup

        from aerobrowse.pruner import _static_signals

        soup = (
            html
            if isinstance(html, BeautifulSoup)
            else BeautifulSoup(html, "html.parser")
        )
        return _static_signals(soup)[0]

    def close(self) -> None:
        if self._native is not None:
            self._native.close()
            self._native = None
        if self._rust is not None:
            self._rust.close()
            self._rust = None
        self.transport.close()
