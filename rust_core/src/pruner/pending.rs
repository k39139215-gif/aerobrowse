//! Evidence for Auto routing only. Never evaluate script text or expose IDs.
use super::{Html, SemanticPruner};
use scraper::ElementRef;
use std::collections::BTreeSet;

#[derive(Default)]
pub(super) struct Pending<'a> {
    writers: BTreeSet<Target<'a>>,
}

#[derive(PartialEq, Eq, PartialOrd, Ord)]
enum Target<'a> {
    Id(&'a str),
    Tag(&'a str),
}

impl<'a> Pending<'a> {
    pub fn script(&mut self, source: &'a str) {
        if let Some(target) = writer(source) {
            self.writers.insert(target);
        }
    }

    // Ordinary static documents need no index or extra visibility walks.
    pub fn unresolved(&self, document: &'a Html) -> bool {
        !self.writers.is_empty()
            && document
                .tree
                .root()
                .descendants()
                .filter_map(ElementRef::wrap)
                .any(|element| {
                    let value = element.value();
                    (self.writers.contains(&Target::Tag(value.name()))
                        || value.attr("id").is_some_and(|id| {
                            !id.is_empty() && self.writers.contains(&Target::Id(id))
                        }))
                        && SemanticPruner::included(element)
                        && SemanticPruner::empty_visible_mount(*element)
                })
    }
}

fn literal(token: &str) -> Option<&str> {
    let quote @ ('\'' | '"') = token.chars().next()? else {
        return None;
    };
    token.strip_prefix(quote)?.strip_suffix(quote)
}

// Only a leading literal registration or assignment, optionally in a timer.
// Quoted examples, comments, comparisons and later callbacks are not evidence.
fn writer(source: &str) -> Option<Target<'_>> {
    let mut tokens = SemanticPruner::record_tokens(source).peekable();
    if tokens.next_if_eq(&"window").is_some() {
        tokens.next_if_eq(&".")?;
    }
    if tokens.next_if_eq(&"customElements").is_some() {
        if !tokens.by_ref().take(3).eq([".", "define", "("]) {
            return None;
        }
        return literal(tokens.next()?).map(Target::Tag);
    }
    if tokens.next_if_eq(&"setTimeout").is_some() {
        tokens.next_if_eq(&"(")?;
        let arrow = tokens.next_if_eq(&"function").is_none();
        if !tokens.by_ref().take(2).eq(["(", ")"])
            || (arrow && !tokens.by_ref().take(2).eq(["=", ">"]))
        {
            return None;
        }
        tokens.next_if_eq(&"{");
    }
    let alias = if matches!(tokens.peek(), Some(&("const" | "let" | "var"))) {
        tokens.next();
        let name = tokens.next()?;
        tokens.next_if_eq(&"=")?;
        Some(name)
    } else {
        None
    };
    if !tokens.by_ref().take(2).eq(["document", "."]) {
        return None;
    }
    let lookup = tokens.next()?;
    tokens.next_if_eq(&"(")?;
    let value = literal(tokens.next()?)?;
    let id = match lookup {
        "getElementById" => value,
        "querySelector" => value.strip_prefix('#')?,
        _ => return None,
    };
    tokens.next_if_eq(&")")?;
    if let Some(name) = alias {
        tokens.next_if_eq(&";")?;
        tokens.next_if_eq(&name)?;
    }
    tokens.next_if_eq(&".")?;
    if !matches!(tokens.next()?, "innerHTML" | "innerText" | "textContent") {
        return None;
    }
    tokens.next_if_eq(&"=")?;
    (!matches!(tokens.next()?, "=" | ">" | ";")).then_some(Target::Id(id))
}
