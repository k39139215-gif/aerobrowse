"""One paged capture per supervised worker. Calls are serialized by the owner."""

import re
import secrets
from collections.abc import Callable, Sequence
from typing import Any

from aerobrowse.errors import AeroError
from aerobrowse.output import compact_action
from aerobrowse.tokens import measure_output

Page = dict[str, Any]
MIN_TOKENS, MAX_TOKENS = 512, 32768
MAX_ACTIONS, MAX_CHARS = 256, 65536


def _span(old: Sequence[Any], new: Sequence[Any]) -> dict[str, int]:
    """A single replace operation, linear even for repeated lines or controls."""
    start = end = 0
    common = min(len(old), len(new))
    while start < common and old[start] == new[start]:
        start += 1
    while start + end < common and old[-1 - end] == new[-1 - end]:
        end += 1
    return {
        "start": start,
        "removed": len(old) - start - end,
        "inserted": len(new) - start - end,
    }


def _properties(actions: list[Page]) -> list[Page]:
    return [{k: v for k, v in a.items() if k != "id"} for a in actions]


def _fit(maximum: int, fits: Callable[[int], bool]) -> int:
    # BPE lengths need not be monotone. Keep a measured fit, not an estimate
    # or a claim that this is the longest possible prefix.
    low, high = 0, maximum
    while low < high:
        mid = (low + high + 1) // 2
        if fits(mid):
            low = mid
        else:
            high = mid - 1
    return low


class Capture:
    def __init__(self, page: Page, previous: "Capture | None"):
        self.metadata: Page = {
            key: page[key]
            for key in (
                "url",
                "title",
                "engine",
                "tab_id",
                "generation",
                "tokenizer",
                "original_tokens",
                "status_code",
                "needs_fidelity",
                "static_incomplete_reasons",
                "fallback_reason",
            )
            if key in page
        }
        self.identifier = secrets.token_hex(16)
        self.markdown: str = page["markdown"]
        self.actions = [compact_action(a) for a in page["actions"]]
        self.cursor: str | None = None
        self.text_pos, self.text_end = 0, len(self.markdown)
        self.action_pos, self.action_end = 0, len(self.actions)
        if previous is not None:
            text = _span(previous.markdown, self.markdown)
            actions = _span(_properties(previous.actions), _properties(self.actions))
            self.text_pos = text["start"]
            self.text_end = self.text_pos + text["inserted"]
            self.action_pos = actions["start"]
            self.action_end = self.action_pos + actions["inserted"]
            title = self.metadata["title"] != previous.metadata["title"]
            url = self.metadata["url"] != previous.metadata["url"]
            self.metadata.update(
                since=previous.identifier,
                changes={
                    "markdown": text,
                    "actions": actions,
                    "title": title,
                    "url": url,
                },
                changed=title
                or url
                or any(s["removed"] or s["inserted"] for s in (text, actions)),
            )

    def read(self, limit: int, envelope: tuple[str, str]) -> Page:
        start, index = self.text_pos, self.action_pos
        cursor = secrets.token_hex(16)
        response: Page = dict(
            self.metadata,
            success=True,
            output_format="diff" if "since" in self.metadata else "paged",
            content_trust="untrusted_page_data",
            snapshot_id=self.identifier,
            request_id=envelope[0],
            session_id=envelope[1],
            markdown_offset=start,
            action_offset=index,
            markdown_chars=len(self.markdown),
            action_count=len(self.actions),
        )

        def fits(chars: int, count: int) -> bool:
            more = start + chars < self.text_end or index + count < self.action_end
            response.update(
                markdown=self.markdown[start : start + chars],
                actions=self.actions[index : index + count],
                next_cursor=cursor if more else None,
            )
            return measure_output(response)["serialized_output"]["tokens"] <= limit

        available = min(MAX_ACTIONS, self.action_end - index)
        length = min(MAX_CHARS, self.text_end - start)
        # A label can be referenced by many controls. Grow probes from one
        # action so a small page never serializes the entire expanded batch.
        count = 0
        while count < available:
            probe = min(available, max(1, 2 * count))
            if not fits(0, probe):

                def fits_more(extra: int, base: int = count) -> bool:
                    return fits(0, base + extra)

                count += _fit(probe - count - 1, fits_more)
                break
            count = probe

        # Finishing the capture can be cheaper than including a cursor.
        chars = length
        if count + 1 == available and fits(length, available):
            count = available
        elif available and not count:
            raise AeroError(
                "TOKEN_BUDGET_TOO_SMALL",
                "Increase max_tokens to fit the next action",
            )
        elif not fits(length, count):
            chars = _fit(length, lambda n: fits(n, count))
            if (length and not chars and not count) or not fits(chars, count):
                raise AeroError(
                    "TOKEN_BUDGET_TOO_SMALL",
                    "Increase max_tokens to fit the snapshot metadata and text",
                )
        self.text_pos += chars
        self.action_pos += count
        self.cursor = response["next_cursor"]
        return response


class SnapshotViews:
    def __init__(self) -> None:
        self.current: Capture | None = None
        # The latest full text can differ from the retained diff base. Keep a
        # reference only to text returned by an admitted worker operation.
        self.markdown: str | None = None

    def run(
        self,
        operation: str,
        options: Page,
        envelope: tuple[str, str] | None,
        execute: Callable[[], Page],
    ) -> Page:
        limit = options.pop("max_tokens", None)
        cursor = options.pop("cursor", None)
        since = options.pop("since", None)
        current = self.current
        if limit is not None and (
            type(limit) is not int
            or not MIN_TOKENS <= limit <= MAX_TOKENS
            or operation not in {"navigate", "snapshot"}
            or envelope is None
            or options.get("compact", False) is not False
        ):
            raise AeroError(
                "INVALID_ARGUMENT", "Use max_tokens from 512 to 32768 without compact"
            )
        reference = cursor if cursor is not None else since
        if reference is not None:
            if (
                operation != "snapshot"
                or limit is None
                or envelope is None
                or (cursor is not None and since is not None)
                or not isinstance(reference, str)
                or not re.fullmatch("[0-9a-f]{32}", reference)
            ):
                raise AeroError(
                    "INVALID_ARGUMENT",
                    "Supply a budget and one valid snapshot reference",
                )
            if current is None or reference != (
                current.cursor if cursor else current.identifier
            ):
                raise AeroError("STALE_SNAPSHOT", "Request a new budgeted snapshot")
            if cursor is not None:
                return current.read(limit, envelope)
        if operation == "find_text":
            if self.markdown is None:
                raise AeroError("NO_ACTIVE_PAGE", "Capture a page before searching")
            return find_text(self.markdown, **options)
        if operation in {
            "navigate",
            "new_tab",
            "switch_tab",
            "close_tab",
            "back",
            "forward",
            "reload",
        }:
            self.current = None
            self.markdown = None
        elif current is not None and operation not in {
            "screenshot",
            "tabs",
            "capabilities",
            "network_requests",
            "console_messages",
        }:
            current.cursor = None
        page = execute()
        if (page.get("success") or page.get("synchronized")) and "markdown" in page:
            self.markdown = page["markdown"]
        if limit is None or envelope is None:
            return page
        if not page.get("success"):
            # HTTP error pages may themselves contain an entire document.
            error = page["error"]
            return AeroError(error["code"], error["message"]).result()
        if since and current and page.get("tab_id") != current.metadata.get("tab_id"):
            self.current = None
            raise AeroError("STALE_SNAPSHOT", "Active tab changed")
        capture = Capture(page, current if since else None)
        result = capture.read(limit, envelope)
        self.current = capture
        return result


def find_text(
    markdown: str, query: str, case_sensitive: bool = False, max_results: int = 5
) -> Page:
    """Search complete characters in a retained capture without paging it."""
    if (
        not isinstance(query, str)
        or not 1 <= len(query) <= 512
        or not isinstance(case_sensitive, bool)
        or type(max_results) is not int
        or not 1 <= max_results <= 20
    ):
        raise AeroError("INVALID_ARGUMENT", "Invalid text search options")
    original_offsets: list[int] = []
    if case_sensitive:
        haystack, needle = markdown, query
    else:
        folded: list[str] = []
        for original_index, character in enumerate(markdown):
            value = character.casefold()
            folded.append(value)
            original_offsets.extend([original_index] * len(value))
        haystack, needle = "".join(folded), query.casefold()
    matches: list[dict[str, Any]] = []
    offset = 0
    truncated = False
    while True:
        index = haystack.find(needle, offset)
        if index < 0:
            break
        end_index = index + len(needle)
        if not case_sensitive:
            starts_character = (
                index == 0 or original_offsets[index] != original_offsets[index - 1]
            )
            ends_character = (
                end_index == len(haystack)
                or original_offsets[end_index - 1] != original_offsets[end_index]
            )
            if not starts_character or not ends_character:
                # A match must cover complete original characters. Casefold can expand
                # one character (for example ß -> ss), so a partial match is spurious.
                offset = index + 1
                continue
        if len(matches) == max_results:
            truncated = True
            break
        original_start = original_offsets[index] if not case_sensitive else index
        original_end = (
            original_offsets[end_index - 1] + 1 if not case_sensitive else end_index
        )
        matches.append(
            {
                "position": original_start,
                "snippet": markdown[
                    max(0, original_start - 80) : min(len(markdown), original_end + 80)
                ],
            }
        )
        offset = end_index
    return {
        "success": True,
        "query": query,
        "case_sensitive": case_sensitive,
        "matches": matches,
        "truncated": truncated,
    }
