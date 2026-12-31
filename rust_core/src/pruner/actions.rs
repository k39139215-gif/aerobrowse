//! Sparse declarations from source markup. Never export IDREFs or input values.
use super::SemanticPruner;
use scraper::ElementRef;
use serde_json::{Map, Value};
use std::collections::{HashMap, HashSet};

type Fields = Map<String, Value>;

fn control(node: ElementRef<'_>) -> bool {
    matches!(
        node.value().name(),
        "input" | "select" | "textarea" | "button"
    )
}

pub(super) fn disabled(node: ElementRef<'_>, exempt_legends: &HashSet<ego_tree::NodeId>) -> bool {
    if node.attr("disabled").is_some()
        || node
            .attr("aria-disabled")
            .is_some_and(|s| s.eq_ignore_ascii_case("true"))
    {
        return true;
    }
    if !control(node) {
        return false;
    }
    let mut child = node;
    for parent in node.ancestors().filter_map(ElementRef::wrap) {
        if parent.value().name() == "fieldset"
            && parent.attr("disabled").is_some()
            && !exempt_legends.contains(&child.id())
        {
            return true;
        }
        child = parent;
    }
    false
}

fn summary(node: ElementRef<'_>) -> Option<String> {
    let mut text = String::new();
    for (i, child) in node.descendants().enumerate() {
        if i >= 64 {
            return None;
        }
        let scraper::node::Node::Text(s) = child.value() else {
            continue;
        };
        let parent = ElementRef::wrap(child.parent()?)?;
        if !SemanticPruner::included(parent)
            || child
                .ancestors()
                .filter_map(ElementRef::wrap)
                .any(|p| matches!(p.value().name(), "input" | "select" | "textarea"))
        {
            continue;
        }
        if s.len() > 640 {
            return None;
        }
        for word in s.split_whitespace() {
            if !text.is_empty() {
                text.push(' ');
            }
            text.push_str(word);
        }
        if text.len() > 640 {
            return None;
        }
    }
    (!text.is_empty()).then_some(text)
}

fn language(value: &str) -> bool {
    let mut parts = value.split('-');
    let first = parts.next().unwrap_or_default();
    (2..=3).contains(&first.len())
        && first.bytes().all(|b| b.is_ascii_alphabetic())
        && parts.enumerate().all(|(i, s)| {
            i < 2 && (2..=8).contains(&s.len()) && s.bytes().all(|b| b.is_ascii_alphanumeric())
        })
}

fn shortcut(value: &str) -> bool {
    let Some((mods, key)) = value.rsplit_once('+') else {
        return false;
    };
    key.len() == 1
        && key.as_bytes()[0].is_ascii_alphanumeric()
        && mods
            .split('+')
            .enumerate()
            .all(|(i, s)| i < 4 && matches!(s, "Alt" | "Control" | "Shift" | "Meta"))
}

fn digits(value: &str) -> bool {
    !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit())
}

fn decimal(value: &str) -> bool {
    let value = value.strip_prefix('-').unwrap_or(value);
    value
        .split_once('.')
        .map_or_else(|| digits(value), |(a, b)| digits(a) && digits(b))
}

fn token(key: &str, value: &str) -> bool {
    let boolean = matches!(value, "true" | "false");
    match key {
        "aria-disabled" | "aria-expanded" | "aria-selected" | "aria-busy" => boolean,
        "aria-pressed" | "aria-checked" => boolean || value == "mixed",
        "aria-current" => {
            boolean || matches!(value, "page" | "step" | "location" | "date" | "time")
        }
        "aria-invalid" => boolean || matches!(value, "grammar" | "spelling"),
        "aria-haspopup" => {
            boolean || matches!(value, "menu" | "listbox" | "tree" | "grid" | "dialog")
        }
        "inputmode" => matches!(
            value,
            "none" | "text" | "decimal" | "numeric" | "tel" | "search" | "email" | "url"
        ),
        _ => false,
    }
}

fn autofill(value: &str) -> Option<String> {
    let words: Vec<_> = value.split_whitespace().take(3).collect();
    let field = match words.as_slice() {
        [field] | ["shipping" | "billing", field] => *field,
        _ => return None,
    };
    matches!(
        field,
        "on" | "off"
            | "name"
            | "given-name"
            | "family-name"
            | "email"
            | "tel"
            | "postal-code"
            | "country"
            | "street-address"
            | "address-line1"
            | "address-line2"
            | "username"
            | "new-password"
            | "current-password"
            | "one-time-code"
    )
    .then(|| words.join(" "))
}

fn link(node: ElementRef<'_>, out: &mut Fields) {
    if let Some(name) = node.attr("download") {
        out.insert("download".into(), true.into());
        if let Some((_, extension)) = name.rsplit_once('.') {
            let ext = extension.to_ascii_lowercase();
            if matches!(
                ext.as_str(),
                "pdf"
                    | "csv"
                    | "tsv"
                    | "txt"
                    | "json"
                    | "xml"
                    | "zip"
                    | "png"
                    | "jpg"
                    | "xlsx"
                    | "docx"
            ) {
                out.insert("download_type".into(), ext.into());
            }
        }
    }
    if let Some(rel) = node.attr("rel") {
        let mut known: Vec<_> = rel
            .split_whitespace()
            .map(str::to_ascii_lowercase)
            .filter(|s| {
                matches!(
                    s.as_str(),
                    "alternate"
                        | "author"
                        | "bookmark"
                        | "external"
                        | "help"
                        | "license"
                        | "next"
                        | "nofollow"
                        | "noopener"
                        | "noreferrer"
                        | "prev"
                        | "search"
                        | "tag"
                )
            })
            .collect();
        known.sort_unstable();
        known.dedup();
        if !known.is_empty() {
            out.insert("rel".into(), known.join(" ").into());
        }
    }
}

pub(super) fn declarations(
    node: ElementRef<'_>,
    ids: &HashMap<String, ElementRef<'_>>,
    label: &str,
) -> Fields {
    let mut out = Fields::new();
    let tag = node.value().name();
    let kind = node.attr("type").unwrap_or_default();
    let context: Vec<_> = node
        .ancestors()
        .filter_map(ElementRef::wrap)
        .map(|p| p.value().name())
        .filter(|s| {
            matches!(
                *s,
                "del" | "ins" | "strong" | "em" | "mark" | "q" | "aside" | "blockquote"
            )
        })
        .take(4)
        .collect();
    if !context.is_empty() {
        out.insert("context".into(), context.into());
    }
    if tag == "a" {
        link(node, &mut out);
    }
    if tag == "input"
        && (kind.eq_ignore_ascii_case("checkbox") || kind.eq_ignore_ascii_case("radio"))
    {
        out.insert(
            "default_checked".into(),
            node.attr("checked").is_some().into(),
        );
    }
    for (key, value) in node.value().attrs() {
        let v = match key {
            "aria-describedby" | "aria-controls" | "form" => {
                let (field, refs) = match key {
                    "form"
                        if control(node)
                            && ids.get(value).is_some_and(|n| n.value().name() == "form") =>
                    {
                        ("form_owner", vec![value])
                    }
                    "form" => continue,
                    "aria-controls" => ("controls", value.split_whitespace().take(5).collect()),
                    _ => ("description", value.split_whitespace().take(5).collect()),
                };
                if refs.len() > 4 {
                    continue;
                }
                let text = refs
                    .iter()
                    .filter_map(|id| ids.get(*id))
                    .filter_map(|e| summary(*e))
                    .collect::<Vec<_>>()
                    .join(" ");
                if !text.is_empty() && text.chars().count() <= 160 {
                    out.insert(field.into(), text.into());
                }
                continue;
            }
            "title"
                if value.len() <= 640
                    && !value.trim().is_empty()
                    && value.trim() != label
                    && value.trim().chars().count() <= 160
                    && !value.contains("://") =>
            {
                value.trim().into()
            }
            "multiple" if matches!(tag, "input" | "select") => true.into(),
            "tabindex"
                if value.trim_start_matches('-').len() <= 9
                    && digits(value.strip_prefix('-').unwrap_or(value)) =>
            {
                value.into()
            }
            "maxlength" | "minlength" if control(node) && value.len() <= 9 && digits(value) => {
                value.into()
            }
            "min" | "max" | "step"
                if tag == "input"
                    && (kind.eq_ignore_ascii_case("number")
                        || kind.eq_ignore_ascii_case("range"))
                    && value.len() <= 32
                    && (decimal(value) || key == "step" && value == "any") =>
            {
                value.into()
            }
            "lang" | "hreflang" if (key == "lang" || tag == "a") && language(value) => value.into(),
            "aria-keyshortcuts" if shortcut(value) => value.into(),
            "autocomplete" if control(node) && value.len() <= 64 => {
                match autofill(&value.to_ascii_lowercase()) {
                    Some(s) => s.into(),
                    None => continue,
                }
            }
            "target"
                if tag == "a"
                    && matches!(
                        value.to_ascii_lowercase().as_str(),
                        "_blank" | "_self" | "_parent" | "_top"
                    ) =>
            {
                value.to_ascii_lowercase().into()
            }
            _ if (key.starts_with("aria-") || key == "inputmode")
                && value.len() <= 16
                && token(key, &value.to_ascii_lowercase()) =>
            {
                value.to_ascii_lowercase().into()
            }
            _ => continue,
        };
        out.insert(key.into(), v);
    }
    out
}
