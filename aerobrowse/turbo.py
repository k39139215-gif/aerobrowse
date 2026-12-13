"""Bounded static retrieval through a DNS-pinned network transport."""

from __future__ import annotations

import time
from functools import cached_property
from typing import TYPE_CHECKING, Any

from aerobrowse.errors import AeroError
from aerobrowse.security import Limits, NetworkPolicy, SafeTransport
from aerobrowse.tokens import prewarm

if TYPE_CHECKING:
    from bs4 import BeautifulSoup

    from aerobrowse.pruner import SemanticPruner


class TurboEngine:
    def __init__(self, timeout: int = 12, *, policy: NetworkPolicy | None = None):
        self.policy = policy or NetworkPolicy(limits=Limits(timeout=timeout))
        self.transport = SafeTransport(self.policy, keep_alive=True)

    @cached_property
    def pruner(self) -> SemanticPruner:
        from aerobrowse.pruner import SemanticPruner

        return SemanticPruner()

    def fetch(self, url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
        start = time.monotonic()
        prewarm()
        try:
            response = self.transport.request(url, headers=headers)
            from bs4 import BeautifulSoup

            html = response.body.decode("utf-8", errors="replace")
            if len(response.body) > self.pruner.limits.response_bytes:
                raise AeroError("HTML_TOO_LARGE", "HTML exceeds parser byte limit")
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
        self.transport.close()
