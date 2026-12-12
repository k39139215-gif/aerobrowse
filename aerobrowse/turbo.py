"""Bounded static retrieval through a DNS-pinned network transport."""

import time
from typing import Any

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from bs4.element import PageElement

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
        notice_text: list[str] = []
        visible_words = 0
        mount = False
        stack: list[tuple[PageElement, bool]] = [(soup, False)]
        while stack:
            node, in_noscript = stack.pop()
            if isinstance(node, Comment):
                continue
            if isinstance(node, NavigableString):
                notice_text.append(str(node))
                if not in_noscript:
                    visible_words += len(str(node).split())
            elif isinstance(node, Tag):
                if (
                    node.name
                    in {"script", "style", "template", "svg", "path", "meta", "link"}
                    or node.has_attr("hidden")
                    or node.has_attr("inert")
                    or node.get("aria-hidden") == "true"
                ):
                    continue
                in_noscript = in_noscript or node.name == "noscript"
                if not in_noscript and (
                    node.get("id") in {"root", "app", "__next"}
                    or node.name == "app-root"
                    or node.has_attr("ng-version")
                    or node.has_attr("data-v-app")
                ):
                    mount = True
                stack.extend(
                    (child, in_noscript) for child in reversed(list(node.children))
                )
        text = " ".join(" ".join(notice_text).split()).lower()
        return any(
            notice in text
            for notice in (
                "you need to enable javascript",
                "please enable javascript",
                "please enable js",
            )
        ) or (mount and visible_words < 30)

    def close(self) -> None:
        self.transport.close()
