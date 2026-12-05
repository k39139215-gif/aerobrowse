"""Bounded static retrieval through a DNS-pinned network transport."""

import time
from typing import Any

from bs4 import BeautifulSoup

from aerobrowse.errors import AeroError
from aerobrowse.pruner import SemanticPruner
from aerobrowse.security import Limits, NetworkPolicy, SafeTransport


class TurboEngine:
    def __init__(self, timeout: int = 12, *, policy: NetworkPolicy | None = None):
        self.policy = policy or NetworkPolicy(limits=Limits(timeout=timeout))
        self.transport = SafeTransport(self.policy, keep_alive=True)
        self.pruner = SemanticPruner()

    def fetch(self, url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
        start = time.monotonic()
        try:
            response = self.transport.request(url, headers=headers)
            html = response.body.decode("utf-8", errors="replace")
            if len(response.body) > self.pruner.limits.response_bytes:
                raise AeroError("HTML_TOO_LARGE", "HTML exceeds parser byte limit")
            soup = BeautifulSoup(html, "html.parser")
            needs_fidelity = self._detect_spa_fallback(soup)
            result = self.pruner._prune(soup, html, response.url)
            result.update(
                success=response.status < 400,
                status_code=response.status,
                url=response.url,
                engine="turbo",
                needs_fidelity=needs_fidelity,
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
        soup = (
            html
            if isinstance(html, BeautifulSoup)
            else BeautifulSoup(html, "html.parser")
        )
        explicit = any(
            text in soup.get_text(" ", strip=True).lower()
            for text in (
                "you need to enable javascript",
                "please enable javascript",
                "please enable js",
            )
        )
        text = " ".join(
            str(node).strip()
            for node in soup.find_all(string=True)
            if not any(
                parent.name in {"script", "style", "noscript"}
                for parent in node.parents
            )
        )
        shell = soup.find(
            lambda tag: (
                tag.get("id") in {"root", "app", "__next"}
                or tag.has_attr("ng-version")
                or tag.has_attr("data-v-app")
            )
        )
        return explicit or bool(shell is not None and len(text.split()) < 30)

    def close(self) -> None:
        self.transport.close()
