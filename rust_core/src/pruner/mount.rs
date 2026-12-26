//! A single empty container is the only part of a page this experiment can replace.
use super::{Html, PrunedResult, Selector, SemanticPruner, TokenCounter};
use scraper::{ElementRef, Node};
use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize)]
pub(crate) struct Job {
    pub id: String,
    pub source: String,
    pub module: bool,
}

pub(crate) const MAX_SCRIPT: usize = 32 * 1024;
pub(crate) const MAX_WRITE: usize = 64 * 1024;

fn target(document: &Html) -> Option<ElementRef<'_>> {
    let selector = Selector::parse("#app, #root, #__next").ok()?;
    let mut matches = document.select(&selector);
    let node = matches.next()?;
    (matches.next().is_none()
        && matches!(node.value().name(), "div" | "main" | "section")
        && SemanticPruner::included(node)
        && SemanticPruner::empty_visible_mount(*node))
    .then_some(node)
}

pub(crate) fn plan(html: &str, original: &PrunedResult) -> Option<Job> {
    if html.len() > 256 * 1024
        || (!original.needs_fidelity && !html.contains("setTimeout(") && !html.contains("fetch("))
        || original
            .static_incomplete_reasons
            .as_ref()?
            .iter()
            .any(|r| r != "javascript_shell")
        || original.quality.embedded_content_inaccessible != 0
    {
        return None;
    }
    let document = Html::parse_document(html);
    let node = target(&document)?;
    let id = node.attr("id")?;
    let mut job = None;
    let mut seen_mount = false;
    for element in document
        .tree
        .root()
        .descendants()
        .filter_map(ElementRef::wrap)
    {
        if element.id() == node.id() {
            seen_mount = true;
        }
        match element.value().name() {
            "base" => return None,
            "meta"
                if element
                    .attr("http-equiv")
                    .is_some_and(|s| s.trim().eq_ignore_ascii_case("content-security-policy")) =>
            {
                return None
            }
            "script" => {
                if element.attr("src").is_some() {
                    return None;
                }
                let Some(source) = SemanticPruner::inline_javascript(element) else {
                    continue;
                };
                let module = element
                    .attr("type")
                    .is_some_and(|s| s.trim().eq_ignore_ascii_case("module"));
                if job.is_some()
                    || source.len() > MAX_SCRIPT
                    || (!seen_mount && !module)
                    || SemanticPruner::hidden(element.value())
                    || !SemanticPruner::included(ElementRef::wrap(element.parent()?)?)
                {
                    return None;
                }
                // A long partial page may have an async writer outside the static
                // P1 rule. Don't route unrelated analytics or populated SSR pages.
                if !original.needs_fidelity
                    && !source.starts_with("fetch(")
                    && !source.starts_with("setTimeout(")
                {
                    return None;
                }
                if !source
                    .match_indices("document")
                    .any(|(i, _)| SemanticPruner::literal_write_target(&source[i..]) == Some(id))
                {
                    return None;
                }
                job = Some(Job {
                    id: id.into(),
                    source: source.into(),
                    module,
                });
            }
            _ => {}
        }
    }
    job
}

// Clone only a bounded, validated fragment. Raw string substitution would let a
// closing tag escape the mount, or turn a textContent write into live markup.
fn append(parent: &mut ego_tree::NodeMut<'_, Node>, child: ego_tree::NodeRef<'_, Node>) {
    let mut inserted = parent.append(child.value().clone());
    for node in child.children() {
        append(&mut inserted, node);
    }
}

pub(crate) fn apply(
    html: &str,
    url: &str,
    tokens: &TokenCounter,
    is_html: bool,
    value: &str,
) -> Option<PrunedResult> {
    if value.len() > MAX_WRITE || value.trim().is_empty() {
        return None;
    }
    let mut document = Html::parse_document(html);
    let id = target(&document)?.id();
    let mut parent = document.tree.get_mut(id)?;
    while let Some(mut child) = parent.first_child() {
        child.detach();
    }
    if is_html {
        let fragment = Html::parse_fragment(value);
        SemanticPruner::validate_tree(&fragment).ok()?;
        if fragment.tree.nodes().nth(4096).is_some() {
            return None;
        }
        for child in fragment.root_element().children() {
            append(&mut parent, child);
        }
    } else {
        parent.append(Node::Text(scraper::node::Text { text: value.into() }));
    }
    let mut result =
        SemanticPruner::extract_document(html, url, true, Some(tokens), document).ok()?;
    let reasons = result.static_incomplete_reasons.as_mut()?;
    reasons.retain(|s| s != "javascript_shell");
    if !reasons.is_empty()
        || result.quality.empty_content
        || result.quality.embedded_content_inaccessible != 0
    {
        return None;
    }
    result.needs_fidelity = false;
    result.limitations.push("experimental_native_js".into());
    Some(result)
}
