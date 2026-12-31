"""Bounded semantic HTML extraction. Static actions are informational candidates."""

import re
from typing import Any, ClassVar
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import (
    BeautifulSoup,
    Comment,
    Declaration,
    Doctype,
    NavigableString,
    ProcessingInstruction,
    Tag,
)
from bs4.element import PageElement

from aerobrowse.action_semantics import declarations, inherit_disabled
from aerobrowse.errors import AeroError
from aerobrowse.security import Limits
from aerobrowse.tokens import measure, measure_output

INTERACTIVE = {"button", "a", "input", "textarea", "select", "summary"}
ROLES = {
    "button",
    "link",
    "textbox",
    "checkbox",
    "combobox",
    "radio",
    "switch",
    "menuitem",
}
EMBEDDED_TAGS = {"iframe", "embed", "object"}
LIST_TAGS = {"ul", "ol"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCK_TAGS = {
    "p",
    "div",
    "main",
    "section",
    "article",
    "table",
    "nav",
    "dialog",
    "blockquote",
    "header",
    "footer",
    "ul",
    "ol",
}


def safe_link(value: str, base: str = "") -> str:
    """Strip credentials/query/fragment; extracted query values may be tokens."""
    if not value:
        return ""
    try:
        parts = urlsplit(urljoin(base, value))
        if parts.scheme not in {"http", "https"}:
            return "[unsupported destination]"
        host = parts.hostname or ""
        if ":" in host:
            host = "[" + host + "]"
        if parts.port:
            host += ":" + str(parts.port)
        return urlunsplit((parts.scheme, host, parts.path, "", ""))
    except ValueError:
        return "[invalid destination]"


def _document_base(soup: BeautifulSoup, fallback: str) -> str:
    """Only the first base with an href counts, even if it is invalid."""
    for node in soup.find_all("base", href=True):
        if node.find_parent(["template", "noscript", "svg"]):
            continue
        value = str(node["href"]).strip()
        try:
            resolved = urljoin(fallback, value)
            parts = urlsplit(resolved)
            if (
                parts.scheme in {"http", "https"}
                and parts.hostname
                and not any(c.isspace() for c in parts.hostname)
            ):
                # Validate the port before allowing this base to affect all links.
                _ = parts.port
                return resolved
        except ValueError:
            pass
        break
    return fallback


def _validate_tree(soup: BeautifulSoup, limits: Limits) -> int:
    """Bound recursive rendering with an iterative node/depth check first."""
    stack: list[tuple[Any, int]] = [(soup, 0)]
    count = 0
    while stack:
        node, depth = stack.pop()
        count += 1
        if count > limits.html_nodes or depth > limits.html_depth:
            raise AeroError(
                "HTML_LIMIT_EXCEEDED", "HTML node or nesting limit exceeded"
            )
        if isinstance(node, Tag):
            stack.extend((child, depth + 1) for child in node.children)
    return count


def _document_title(soup: BeautifulSoup, html: str) -> str:
    if soup.title:
        return soup.title.get_text(" ", strip=True)
    return "Untitled Page" if html else ""


RESERVED_HYPHENATED = {
    "font-face",
    "font-face-src",
    "font-face-uri",
    "font-face-format",
    "font-face-name",
    "missing-glyph",
    "color-profile",
    "annotation-xml",
}
NON_CONTENT_STRINGS = (Comment, Declaration, Doctype, ProcessingInstruction)


def _hidden(tag: Tag) -> bool:
    return (
        tag.has_attr("hidden")
        or tag.has_attr("inert")
        or tag.get("aria-hidden") == "true"
        or (tag.name == "input" and str(tag.get("type", "")).lower() == "hidden")
    )


def has_closed_shadow(html: str, limits: Limits) -> bool:
    """Chromium consumes declarative templates before isolated worlds can see them."""
    soup = BeautifulSoup(html, "html.parser")
    _validate_tree(soup, limits)
    for template in soup.find_all("template", shadowrootmode=True):
        if str(template["shadowrootmode"]).lower() == "closed" and not any(
            _hidden(parent) or parent.name in {"noscript", "template"}
            for parent in template.parents
        ):
            return True
    return False


_TIMER = re.compile(r"setTimeout\s*\(\s*(?:function\s*\(\s*\)|\(\s*\)\s*=>)\s*\{?")
_REGISTER = re.compile(r"""customElements\s*\.\s*define\s*\(\s*(['"])([^'"]+)\1""")
_WRITER = re.compile(
    r"(?:(?:let|var|const)\s+(?P<alias>\w+)\s*=\s*)?"
    r"document\s*\.\s*(querySelector|getElementById)\s*\(\s*"
    r"""(['"])([^'"]+)\3\s*\)\s*"""
    r"(?(alias);\s*(?P=alias)\s*)"
    r"\.\s*(?:innerHTML|innerText|textContent)\s*=(?!=|>)\s*[^\s;]"
)


def _mount_writer(script: Tag) -> tuple[str, str] | None:
    """Recognize a leading literal write or registration, never execute it."""
    if script.has_attr("src") or script.has_attr("nomodule"):
        return None
    if str(script.get("type", "")).strip().lower() not in {
        "",
        "module",
        "text/javascript",
        "application/javascript",
    } or (
        not script.has_attr("type")
        and str(script.get("language", "")).lower() not in {"", "javascript"}
    ):
        return None
    source = re.sub(r"^window\s*\.\s*", "", str(script.string or "").lstrip())
    if registration := _REGISTER.match(source):
        return "tag", registration[2]
    if timer := _TIMER.match(source):
        source = source[timer.end() :].lstrip()
    if write := _WRITER.match(source):
        if write[2] == "getElementById":
            return "id", write[4]
        if write[4].startswith("#"):
            return "id", write[4][1:]
    return None


def _empty_mount(node: Tag) -> bool:
    for parent in (node, *node.parents):
        for rule in str(parent.get("style", "")).lower().split(";"):
            key, _, value = rule.partition(":")
            if (key.strip(), value.partition("!")[0].strip()) in {
                ("display", "none"),
                ("visibility", "hidden"),
            }:
                return False
    return all(
        isinstance(c, Comment) or (isinstance(c, NavigableString) and not c.strip())
        for c in node.contents
    )


def _static_signals(soup: BeautifulSoup) -> tuple[bool, list[str]]:
    """Inspect the bounded DOM before pruning. Noscript supplies notice text only."""
    notice_text: list[str] = []
    visible_words = 0
    mount = iframe = custom = shadow = False
    busy = False
    writers: set[tuple[str, str]] = set()
    candidates: list[tuple[tuple[str, str], Tag]] = []
    stack: list[tuple[PageElement, bool]] = [(soup, False)]
    while stack:
        node, noscript = stack.pop()
        if isinstance(node, NON_CONTENT_STRINGS):
            continue
        if isinstance(node, NavigableString):
            notice_text.append(str(node))
            if not noscript:
                visible_words += len(node.split())
            continue
        if not isinstance(node, Tag) or _hidden(node):
            continue
        tag = node.name
        noscript = noscript or tag == "noscript"
        if tag == "template" and not noscript:
            shadow |= node.has_attr("shadowrootmode") or node.has_attr("shadowroot")
        if tag == "script" and not noscript and (writer := _mount_writer(node)):
            writers.add(writer)
        if tag != "noscript" and tag in SemanticPruner.UNWANTED_TAGS:
            continue
        if not noscript:
            mount |= (
                node.get("id") in {"root", "app", "__next"}
                or tag == "app-root"
                or node.has_attr("ng-version")
                or node.has_attr("data-v-app")
            )
            iframe |= tag == "iframe" and (
                node.has_attr("src") or node.has_attr("srcdoc")
            )
            is_custom = "-" in tag and tag not in RESERVED_HYPHENATED
            custom |= is_custom
            if is_custom:
                candidates.append((("tag", tag), node))
            if node.attrs:
                busy |= str(node.get("aria-busy", "")).lower() == "true"
                if node.get("id"):
                    candidates.append((("id", str(node["id"])), node))
        stack.extend((child, noscript) for child in reversed(node.contents))
    text = " ".join(" ".join(notice_text).split()).lower()
    notice = any(
        phrase in text
        for phrase in (
            "you need to enable javascript",
            "please enable javascript",
            "please enable js",
        )
    )
    shell = mount and visible_words < 30
    pending = busy or (
        bool(writers)
        and any(
            key in writers and _empty_mount(tag_node) for key, tag_node in candidates
        )
    )
    signals = (
        ("javascript_notice", notice),
        ("javascript_shell", shell),
        ("iframe", iframe),
        ("custom_element", custom),
        ("declarative_shadow", shadow),
        ("pending_content", not shell and pending),
    )
    return notice or shell, [code for code, present in signals if present]


def _sanitize(soup: BeautifulSoup, unwanted_tags: set[str]) -> None:
    for node in soup.find_all(string=lambda s: isinstance(s, NON_CONTENT_STRINGS)):
        node.extract()
    for node in soup.find_all(unwanted_tags):
        node.decompose()
    for node in soup.find_all(_hidden):
        if node.parent:
            node.decompose()
    # Never expose form values, including text/textarea fields and selected tokens.
    for node in soup.find_all(["input", "textarea", "select"]):
        if node.name == "textarea":
            node.clear()
        node.attrs.pop("value", None)


def _interactive_candidate(node: Tag) -> bool:
    if node.name not in INTERACTIVE and str(node.get("role", "")) not in ROLES:
        return False
    return node.name != "a" or node.has_attr("href")


def _referenced_label(
    node: Tag, soup: BeautifulSoup, identifiers: dict[str, Tag] | None = None
) -> str:
    if not node.get("aria-labelledby"):
        return ""
    return " ".join(
        _label_text(found)
        for identifier in str(node["aria-labelledby"]).split()
        if isinstance(
            found := identifiers.get(identifier)
            if identifiers is not None
            else soup.find(id=identifier),
            Tag,
        )
    )


def _expanded_label(node: Tag, text: str) -> str:
    if text.endswith(("...", "…")):
        return str(node.get("title", "")).strip() or text
    return text


def _action_label(
    node: Tag,
    soup: BeautifulSoup,
    identifiers: dict[str, Tag],
    labels_by_target: dict[str, list[Tag]],
) -> str:
    label = (
        _referenced_label(node, soup, identifiers).strip()
        or str(node.get("aria-label") or "").strip()
    )
    if not label and node.get("id"):
        labels = labels_by_target.get(str(node["id"]), [])
        label = " ".join(_label_text(item) for item in labels)
    if not label and (wrapped := node.find_parent("label")) is not None:
        label = _label_text(wrapped)
    text = node.get_text(" ", strip=True)
    if not text:
        text = " ".join(str(image.get("alt", "")) for image in node.find_all("img"))
    text = _expanded_label(node, text)
    return label or text or str(node.get("placeholder") or node.get("title") or "")


def _label_text(label: Tag) -> str:
    """A control's option values and descendant controls are not its label."""
    parts = []
    for text in label.find_all(string=True):
        if not any(
            parent.name in {"input", "textarea", "select"} for parent in text.parents
        ):
            parts.append(str(text).strip())
    return " ".join(part for part in parts if part)


def _action(
    node: Tag,
    soup: BeautifulSoup,
    base_url: str,
    index: int,
    identifiers: dict[str, Tag],
    labels_by_target: dict[str, list[Tag]],
) -> dict[str, Any]:
    label = _action_label(node, soup, identifiers, labels_by_target)
    return {
        "id": str(index),
        "tag": node.name,
        "element_type": node.name,
        "label": label,
        "accessible_name": label,
        "role": str(node.get("role", "")),
        "input_type": str(node.get("type", "")),
        "value": None,
        "disabled": node.has_attr("disabled")
        or str(node.get("aria-disabled", "")).lower() == "true",
        "visible": None,
        "executable": False,
        "generation": None,
        "href": safe_link(str(node.get("href", "")), base_url),
        "name": str(node.get("name", "")),
        "attributes": declarations(node, identifiers, label),
    }


def _actions(soup: BeautifulSoup, base_url: str) -> list[dict[str, Any]]:
    identifiers: dict[str, Tag] = {}
    labels_by_target: dict[str, list[Tag]] = {}
    candidates = []
    for node in soup.find_all(True):
        if node.has_attr("id"):
            identifiers.setdefault(str(node["id"]), node)
        if node.name == "label" and node.has_attr("for"):
            labels_by_target.setdefault(str(node["for"]), []).append(node)
        if _interactive_candidate(node):
            candidates.append(node)
    return [
        _action(node, soup, base_url, index, identifiers, labels_by_target)
        for index, node in enumerate(candidates, 1)
    ]


def _table_text(node: Tag, table: Tag) -> str:
    if node.find("table") is None:
        return " ".join(
            str(text).strip()
            for text in node.find_all(string=True)
            if str(text).strip()
        )
    return " ".join(
        str(text).strip()
        for text in node.find_all(string=True)
        if text.find_parent("table") is table and str(text).strip()
    )


def _table_cell(
    cell: Tag, table: Tag, indexes: dict[int, int], own_headers: dict[str, str]
) -> dict[str, Any]:
    headers = cell.get("headers", [])
    if isinstance(headers, str):
        headers = headers.split()
    return {
        "text": _table_text(cell, table),
        "header": cell.name == "th",
        "id": cell.get("id"),
        "scope": cell.get("scope"),
        "headers": headers,
        "resolved_headers": [
            {"id": identifier, "text": own_headers[identifier]}
            for identifier in headers
            if identifier in own_headers
        ],
        "nested_tables": [
            indexes[id(child)]
            for child in cell.find_all("table")
            if child.find_parent("table") is table
        ],
        "rowspan": cell.get("rowspan", "1"),
        "colspan": cell.get("colspan", "1"),
    }


def _header_applies(
    header: dict[str, Any], row: int, column: int, width: int, group: int
) -> bool:
    horizontal = header["column"] < column + width and header["end_column"] > column
    left = header["column"] < column
    scope = header["scope"]
    if scope in {"col", "colgroup"}:
        return header["row"] < row and horizontal
    if scope == "row":
        return header["row"] <= row < header["end_row"] and left
    if scope == "rowgroup":
        return header["group"] == group and header["row"] <= row and left
    if not scope:
        return (header["row"] < row and horizontal) or (header["row"] == row and left)
    return False


def _associate_headers(rows: list[list[dict[str, Any]]], groups: list[int]) -> None:
    """Infer common row/column relationships without allocating a span-sized grid.

    Explicit headers stay authoritative. These conservative relationships do not
    claim the full HTML header-assignment algorithm for arbitrary malformed tables.
    """
    active: list[tuple[int, int, int]] = []
    headers: list[dict[str, Any]] = []
    associations = 0
    for row_index, cells in enumerate(rows):
        if row_index and groups[row_index] != groups[row_index - 1]:
            active = []
        active = [span for span in active if span[2] > row_index]
        column = 0
        for cell in cells:
            width = max(1, min(1000, _list_number(cell["colspan"], 1)))
            height = max(1, min(65534, _list_number(cell["rowspan"], 1)))
            while True:
                occupied = [
                    end
                    for start, end, _ in active
                    if start < column + width and end > column
                ]
                if not occupied:
                    break
                column = max(occupied)
            cell["position"] = {"row": row_index, "column": column}
            cell["inferred_headers"] = []
            cell["header_inference_limited"] = False
            if not cell["headers"]:
                for header in headers:
                    associations += 1
                    if associations > 100000:
                        cell["header_inference_limited"] = True
                        break
                    scope = header["scope"]
                    if _header_applies(
                        header, row_index, column, width, groups[row_index]
                    ):
                        cell["inferred_headers"].append(
                            {
                                "text": header["text"],
                                "row": header["row"],
                                "column": header["column"],
                                "scope": scope or "auto",
                            }
                        )
            if cell["header"]:
                headers.append(
                    {
                        "text": cell["text"],
                        "row": row_index,
                        "column": column,
                        "end_column": column + width,
                        "end_row": row_index + height,
                        "scope": cell["scope"],
                        "group": groups[row_index],
                    }
                )
            if height > 1:
                active.append((column, column + width, row_index + height))
            column += width


def _table(table: Tag, indexes: dict[int, int]) -> dict[str, Any]:
    own_headers = {
        str(header["id"]): _table_text(header, table)
        for header in table.find_all("th", id=True)
        if header.find_parent("table") is table
    }
    rows = []
    groups = []
    for row in table.find_all("tr"):
        if row.find_parent("table") is table:
            group = row.find_parent(["thead", "tbody", "tfoot"])
            groups.append(id(group) if group is not None else id(table))
            rows.append(
                [
                    _table_cell(cell, table, indexes, own_headers)
                    for cell in row.find_all(["th", "td"], recursive=False)
                ]
            )
    _associate_headers(rows, groups)
    parent = table.find_parent("table")
    parent_cell = table.find_parent(["td", "th"])
    location = None
    if parent is not None and parent_cell is not None:
        parent_rows = [
            row for row in parent.find_all("tr") if row.find_parent("table") is parent
        ]
        for row_index, row in enumerate(parent_rows):
            for column, cell in enumerate(row.find_all(["td", "th"], recursive=False)):
                if cell is parent_cell:
                    location = {"row": row_index, "column": column}
    caption = table.find("caption", recursive=False)
    return {
        "caption": _table_text(caption, table) if isinstance(caption, Tag) else "",
        "rows": rows,
        "parent_table": indexes[id(parent)] if parent is not None else None,
        "parent_cell": location,
    }


def _render_embedded(node: Tag, base_url: str) -> str:
    label = str(node.get("title") or node.get("aria-label") or node.name)
    destination = safe_link(str(node.get("src") or node.get("data") or ""), base_url)
    return "\n[Embedded content inaccessible: " + label + " " + destination + "]\n"


def _render_image(node: Tag, base_url: str) -> str:
    return (
        "!["
        + str(node.get("alt", ""))
        + "]("
        + safe_link(str(node.get("src", "")), base_url)
        + ")"
    )


def _render_input(node: Tag) -> str:
    label = str(node.get("aria-label") or node.get("placeholder") or "")
    checked = " checked" if node.has_attr("checked") else ""
    return "[input " + str(node.get("type", "text")) + " " + label + checked + "]"


def _render_link(node: Tag, text: str, base_url: str) -> str:
    label = _expanded_label(node, text.strip())
    return "[" + label + "](" + safe_link(str(node.get("href", "")), base_url) + ")"


def _format_container(node: Tag, text: str, depth: int, base_url: str) -> str:
    tag = node.name
    if tag == "a":
        return _render_link(node, text, base_url)
    if tag in HEADING_TAGS:
        return "\n\n" + "#" * int(tag[1]) + " " + text.strip() + "\n\n"
    if tag == "li":
        return "\n" + "  " * max(0, depth - 1) + "- " + text.strip() + "\n"
    if tag in {"td", "th"}:
        return " " + text.strip().replace("|", "\\|") + " |"
    if tag == "tr":
        return "\n|" + text + "\n"
    if tag == "br":
        return "\n"
    if tag == "pre":
        return "\n```\n" + text + "\n```\n"
    if tag in BLOCK_TAGS:
        return "\n" + text.strip() + "\n"
    return text


def _render(node: Any, base_url: str, depth: int = 0) -> str:
    if isinstance(node, NavigableString):
        return str(node)
    if not isinstance(node, Tag):
        return ""
    if node.name in EMBEDDED_TAGS:
        return _render_embedded(node, base_url)
    if node.name == "img":
        return _render_image(node, base_url)
    if node.name == "input":
        return _render_input(node)
    if node.name in LIST_TAGS:
        return _render_list(node, base_url, depth)
    child_depth = depth + (1 if node.name in LIST_TAGS else 0)
    text = "".join(_render(child, base_url, child_depth) for child in node.children)
    return _format_container(node, text, depth, base_url)


def _list_number(value: Any, default: int) -> int:
    # HTML list ordinals are signed 32-bit integers; malformed values use defaults.
    try:
        number = int(str(value))
        return number if -(2**31) <= number < 2**31 else default
    except (ValueError, TypeError):
        return default


def _render_list(node: Tag, base_url: str, depth: int) -> str:
    items = node.find_all("li", recursive=False)
    reverse = node.name == "ol" and node.has_attr("reversed")
    ordinal = _list_number(node.get("start"), len(items) if reverse else 1)
    rendered = []
    for child in node.children:
        if isinstance(child, Tag) and child.name == "li":
            ordinal = _list_number(child.get("value"), ordinal)
            marker = str(ordinal) + ". " if node.name == "ol" else "- "
            content = "".join(
                _render(part, base_url, depth + 1) for part in child.children
            ).strip()
            rendered.append("  " * depth + marker + content)
            ordinal += -1 if reverse else 1
        else:
            content = _render(child, base_url, depth + 1).strip("\n")
            if content.strip():
                rendered.append(content)
    return "\n" + "\n".join(rendered) + "\n"


def _landmarks(soup: BeautifulSoup) -> list[dict[str, str]]:
    landmark_roles = {
        "main": "main",
        "nav": "navigation",
        "aside": "complementary",
        "dialog": "dialog",
        "search": "search",
    }
    landmarks = [
        {
            "role": str(node.get("role") or landmark_roles.get(node.name, "")),
            "label": str(node.get("aria-label") or _referenced_label(node, soup)),
        }
        for node in soup.find_all(True)
        if node.name in landmark_roles
        or node.get("role")
        in {
            "main",
            "navigation",
            "complementary",
            "dialog",
            "search",
            "banner",
            "contentinfo",
        }
    ]
    return landmarks


def _language_regions(soup: BeautifulSoup) -> tuple[list[dict[str, str]], int]:
    language_regions: list[dict[str, str]] = []
    language_region_count = 0
    for node in soup.find_all(["p", "span", "section", "article", "div"]):
        if not node.has_attr("lang") and not node.has_attr("dir"):
            continue
        language_region_count += 1
        if len(language_regions) >= 256:
            continue
        parts = []
        length = 0
        for text in node.stripped_strings:
            parts.append(text[: 4096 - length])
            length += min(len(text), 4096 - length) + 1
            if length >= 4096:
                break
        language_regions.append(
            {
                "language": str(node.get("lang", ""))[:128],
                "direction": str(node.get("dir", ""))[:8],
                "text": " ".join(parts)[:4096],
            }
        )
    return language_regions, language_region_count


class SemanticPruner:
    UNWANTED_TAGS: ClassVar[set[str]] = {
        "script",
        "style",
        "noscript",
        "svg",
        "path",
        "meta",
        "link",
        "template",
    }

    def __init__(self, *, limits: Limits | None = None, tokenizer: str = "cl100k_base"):
        self.limits, self.tokenizer = limits or Limits(), tokenizer

    def prune(
        self,
        html: str,
        base_url: str = "",
        *,
        live_actions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if len(html.encode("utf-8")) > self.limits.response_bytes:
            raise AeroError("HTML_TOO_LARGE", "HTML exceeds parser byte limit")
        soup = BeautifulSoup(html, "html.parser")
        return self._prune(soup, html, base_url, live_actions=live_actions)

    def _prune(
        self,
        soup: BeautifulSoup,
        html: str,
        base_url: str,
        *,
        live_actions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        count = _validate_tree(soup, self.limits)
        signals = _static_signals(soup) if live_actions is None else None
        base_url = _document_base(soup, base_url)
        if live_actions is None and re.search(r"<fieldset", html, re.IGNORECASE):
            inherit_disabled(soup)
        _sanitize(soup, self.UNWANTED_TAGS)
        title = _document_title(soup, html)
        embedded = soup.find_all(list(EMBEDDED_TAGS))
        tables = soup.find_all("table")
        indexes = {id(table): index for index, table in enumerate(tables)}
        markdown = re.sub(
            r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", _render(soup, base_url)
        ).strip()
        root = soup.html or soup
        landmarks = _landmarks(soup)
        language_regions, language_region_count = _language_regions(soup)
        structured_tables = [_table(table, indexes) for table in tables]
        inference_limited = any(
            cell["header_inference_limited"]
            for table in structured_tables
            for row in table["rows"]
            for cell in row
        )
        result = {
            "title": title,
            "document": {
                "language": str(root.get("lang", ""))[:128],
                "direction": str(root.get("dir", ""))[:8],
            },
            "landmarks": landmarks[:256],
            "language_regions": language_regions[:256],
            "markdown": markdown,
            "actions": _actions(soup, base_url)
            if live_actions is None
            else live_actions,
            "tables": structured_tables,
            "original_chars": len(html),
            "pruned_chars": len(markdown),
            "character_reduction_pct": round((1 - len(markdown) / len(html)) * 100, 2)
            if html
            else 0.0,
            "quality": {
                "node_count": count,
                "empty_content": not bool(markdown),
                "embedded_content_inaccessible": len(embedded),
                "visibility_verified": False,
                "missing_content_indicators": (["embedded_content"] if embedded else [])
                + (["table_header_inference_limited"] if inference_limited else [])
                + (
                    ["semantic_metadata_truncated"]
                    if len(landmarks) > 256 or language_region_count > 256
                    else []
                ),
            },
        }
        if signals is not None:
            result["needs_fidelity"], result["static_incomplete_reasons"] = signals
        result.update(measure(html, markdown, self.tokenizer))
        result.update(measure_output(result))
        return result
