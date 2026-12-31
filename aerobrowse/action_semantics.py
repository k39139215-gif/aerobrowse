"""Sparse, bounded source declarations. Never copy control values or DOM ids."""

import re
from itertools import islice
from typing import Any

from bs4 import BeautifulSoup, NavigableString, Tag

_FORM = {"input", "textarea", "select", "button"}
_CONTEXT = {"del", "ins", "strong", "em", "mark", "q", "aside", "blockquote"}
_BOOL = {"true", "false"}
_TOKENS = {
    "aria-disabled": _BOOL,
    "aria-pressed": _BOOL | {"mixed"},
    "aria-checked": _BOOL | {"mixed"},
    "aria-expanded": _BOOL,
    "aria-selected": _BOOL,
    "aria-busy": _BOOL,
    "aria-current": _BOOL | {"page", "step", "location", "date", "time"},
    "aria-invalid": _BOOL | {"grammar", "spelling"},
    "aria-haspopup": _BOOL | {"menu", "listbox", "tree", "grid", "dialog"},
    "inputmode": {
        "none",
        "text",
        "decimal",
        "numeric",
        "tel",
        "search",
        "email",
        "url",
    },
}
_REL = {
    "alternate",
    "author",
    "bookmark",
    "external",
    "help",
    "license",
    "next",
    "nofollow",
    "noopener",
    "noreferrer",
    "prev",
    "search",
    "tag",
}
_FORMATS = {
    "pdf",
    "csv",
    "tsv",
    "txt",
    "json",
    "xml",
    "zip",
    "png",
    "jpg",
    "xlsx",
    "docx",
}
_AUTOFILL = {
    "on",
    "off",
    "name",
    "given-name",
    "family-name",
    "email",
    "tel",
    "postal-code",
    "country",
    "street-address",
    "address-line1",
    "address-line2",
    "username",
    "new-password",
    "current-password",
    "one-time-code",
}


def inherit_disabled(soup: BeautifulSoup) -> None:
    # A hidden first legend still occupies the exemption. Run before sanitizing.
    disabled = {
        id(f): f.find("legend", recursive=False)
        for f in soup.find_all("fieldset", disabled=True)
    }
    if not disabled:
        return
    for control in soup.find_all(_FORM):
        child = control
        for parent in control.parents:
            if id(parent) in disabled and disabled[id(parent)] is not child:
                control["disabled"] = ""
                break
            child = parent


def _summary(node: Tag) -> str:
    # Skip long or complex references, never truncate a potentially crucial negation.
    parts = []
    length = 0
    for i, text in enumerate(node.descendants):
        if i >= 64:
            return ""
        if not isinstance(text, NavigableString):
            continue
        if len(text) > 160:
            return ""
        if not text.strip():
            continue
        if any(p.name in {"input", "textarea", "select"} for p in text.parents):
            continue
        length += len(text)
        if length > 160:
            return ""
        parts.append(str(text))
    return " ".join(" ".join(parts).split())


def _link_fields(node: Tag, out: dict[str, Any]) -> None:
    target = str(node.get("target", "")).lower()
    if target in {"_blank", "_self", "_parent", "_top"}:
        out["target"] = target
    rel = node.get("rel", [])
    tokens = rel.split() if isinstance(rel, str) else rel
    known = sorted({s.lower() for s in tokens if s.lower() in _REL})
    if known:
        out["rel"] = " ".join(known)
    if node.has_attr("download"):
        out["download"] = True
        _, dot, suffix = str(node["download"]).rpartition(".")
        if dot and suffix.lower() in _FORMATS:
            out["download_type"] = suffix.lower()


def declarations(node: Tag, ids: dict[str, Tag], label: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "required": node.has_attr("required"),
        "readonly": node.has_attr("readonly"),
    }
    context = list(islice((p.name for p in node.parents if p.name in _CONTEXT), 4))
    if context:
        out["context"] = context
    if not node.attrs:
        return out
    for key, raw in node.attrs.items():
        if key in _TOKENS and isinstance(raw, str) and raw.lower() in _TOKENS[key]:
            out[key] = raw.lower()
    for key in ("lang", "hreflang") if node.name == "a" else ("lang",):
        if key in node.attrs and re.fullmatch(
            r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,2}", str(node[key])
        ):
            out[key] = str(node[key])
    if node.has_attr("aria-keyshortcuts") and re.fullmatch(
        r"(?:(?:Alt|Control|Shift|Meta)\+){1,4}[a-zA-Z0-9]",
        str(node["aria-keyshortcuts"]),
    ):
        out["aria-keyshortcuts"] = str(node["aria-keyshortcuts"])
    if node.has_attr("tabindex") and re.fullmatch(
        r"-?[0-9]{1,9}", str(node["tabindex"])
    ):
        out["tabindex"] = str(node["tabindex"])
    title = str(node.get("title", "")).strip()
    if title and title != label and len(title) <= 160 and "://" not in title:
        out["title"] = title
    if node.name == "a":
        _link_fields(node, out)
    if node.name in _FORM:
        kind = str(node.get("type", "")).lower()
        if node.name == "input" and kind in {"checkbox", "radio"}:
            out["default_checked"] = node.has_attr("checked")
        if node.name in {"input", "select"} and node.has_attr("multiple"):
            out["multiple"] = True
        if node.name == "input" and kind in {"number", "range"}:
            for key in ("min", "max", "step"):
                value = str(node.get(key, ""))
                if len(value) <= 32 and (
                    re.fullmatch(r"-?(?:[0-9]+\.)?[0-9]+", value)
                    or (key == "step" and value == "any")
                ):
                    out[key] = value
        for key in ("maxlength", "minlength"):
            if node.has_attr(key) and re.fullmatch(r"[0-9]{1,9}", str(node[key])):
                out[key] = str(node[key])
        if node.has_attr("autocomplete"):
            tokens = str(node["autocomplete"]).lower().split()
            if (
                tokens
                and tokens[-1] in _AUTOFILL
                and tokens[:-1] in ([], ["shipping"], ["billing"])
            ):
                out["autocomplete"] = " ".join(tokens)
    for key, field in (
        ("aria-describedby", "description"),
        ("aria-controls", "controls"),
        ("form", "form_owner"),
    ):
        if key not in node.attrs:
            continue
        raw_ids = str(node[key])
        refs = [raw_ids] if key == "form" else raw_ids.split(None, 4)
        if len(refs) > 4:
            continue
        targets = [ids[ref] for ref in refs if ref in ids]
        if key == "form" and (
            node.name not in _FORM or not targets or targets[0].name != "form"
        ):
            continue
        text = " ".join(filter(None, (_summary(t) for t in targets)))
        if text and len(text) <= 160:
            out[field] = text
    return out
