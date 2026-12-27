"""Optional response projection for readers that need text and live controls."""

from typing import Any

from aerobrowse.tokens import measure_output

_ACTION_FIELDS = frozenset(
    {
        "id",
        "role",
        "tag",
        "label",
        "executable",
        "disabled",
        "checked",
        "input_type",
        "name",
        "attributes",
        "options",
        "href",
    }
)


def compact_action(action: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in action.items() if key in _ACTION_FIELDS}


def compact_snapshot(result: dict[str, Any]) -> dict[str, Any]:
    if not result.get("success") or "markdown" not in result:
        return result
    fields = {
        "success",
        "url",
        "title",
        "engine",
        "session_id",
        "request_id",
        "tab_id",
        "generation",
        "markdown",
        "quality",
        "limits",
        "wait",
        "fallback_reason",
        "needs_fidelity",
        "static_incomplete_reasons",
        "status_code",
        "input_mode",
        "original_tokens",
        "extracted_tokens",
        "tokenizer",
        "elapsed_ms",
    }
    projected = {key: value for key, value in result.items() if key in fields}
    projected["actions"] = [compact_action(a) for a in result.get("actions", [])]
    projected["output_format"] = "compact"
    projected["omitted_fields"] = [
        "tables",
        "document",
        "landmarks",
        "language_regions",
    ]
    projected.update(measure_output(projected))
    return projected
