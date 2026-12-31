use crate::tokenizer::TokenCounter;
use scraper::{Html, Selector};
use serde::{Deserialize, Serialize};
use url::Url;

mod actions;
mod markdown;
#[cfg(all(feature = "native-js", target_os = "linux"))]
pub(crate) mod mount;
mod pending;
mod source_nodes;
mod tables;

const MAX_HTML_NODES: usize = 100_000;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ActionElement {
    pub id: usize,
    pub executable: bool,
    pub tag: String,
    pub label: String,
    pub href: Option<String>,
    pub input_type: Option<String>,
    #[serde(default)]
    pub role: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub disabled: bool,
    #[serde(default)]
    pub required: bool,
    #[serde(default)]
    pub readonly: bool,
    #[serde(default, skip_serializing_if = "serde_json::Map::is_empty")]
    pub attributes: serde_json::Map<String, serde_json::Value>,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct PrunedResult {
    pub title: String,
    pub markdown: String,
    pub actions: Vec<ActionElement>,
    #[serde(default)]
    pub tables: Vec<tables::Table>,
    pub original_chars: usize,
    pub pruned_chars: usize,
    pub character_reduction_pct: f64,
    pub original_tokens: Option<usize>,
    pub extracted_tokens: Option<usize>,
    pub token_reduction_pct: Option<f64>,
    pub tokenizer: Option<String>,
    pub limitations: Vec<String>,
    pub needs_fidelity: bool,
    #[serde(default)]
    pub document: DocumentInfo,
    #[serde(default)]
    pub landmarks: Vec<Landmark>,
    #[serde(default)]
    pub language_regions: Vec<LanguageRegion>,
    #[serde(default)]
    pub quality: Quality,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub static_incomplete_reasons: Option<Vec<String>>,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct DocumentInfo {
    pub language: String,
    pub direction: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Landmark {
    pub role: String,
    pub label: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LanguageRegion {
    pub language: String,
    pub direction: String,
    pub text: String,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct Quality {
    pub node_count: usize,
    pub empty_content: bool,
    pub embedded_content_inaccessible: usize,
    pub visibility_verified: bool,
    pub missing_content_indicators: Vec<String>,
}

pub struct SemanticPruner;

impl SemanticPruner {
    pub fn prune(html_str: &str, base_url: &str) -> Result<PrunedResult, String> {
        Self::prune_with_tokens(html_str, base_url, &TokenCounter::Full)
    }

    pub(crate) fn prune_with_tokens(
        html_str: &str,
        base_url: &str,
        tokens: &TokenCounter,
    ) -> Result<PrunedResult, String> {
        Self::extract(html_str, base_url, true, Some(tokens))
    }

    pub fn prune_live(
        html_str: &str,
        base_url: &str,
        token_metrics: bool,
    ) -> Result<PrunedResult, String> {
        Self::extract(
            html_str,
            base_url,
            false,
            token_metrics.then_some(&TokenCounter::Full),
        )
    }

    fn parse_document(html: &str) -> Result<Html, String> {
        if html.len() > crate::security::MAX_BYTES {
            return Err("HTML_TOO_LARGE".into());
        }
        Ok(Html::parse_document(html))
    }

    fn validate_document(html: &str, document: &Html) -> Result<usize, String> {
        Self::validate_tree(document)?;
        source_nodes::count(html)
    }

    pub(crate) fn prune_markdown(
        html: &str,
        base_url: &str,
        tokens: Option<&TokenCounter>,
    ) -> Result<PrunedResult, String> {
        let document = markdown::parse(html)?;
        let needs_fidelity = markdown::needs_fidelity(&document);
        let base = Self::document_base(&document, base_url);
        let markdown = Self::render_markdown(&document, &base, true);
        let (original_tokens, extracted_tokens) = if let Some(counter) = tokens {
            let (original, extracted) = counter.counts(html, &markdown)?;
            (Some(original), Some(extracted))
        } else {
            (None, None)
        };
        Ok(PrunedResult {
            markdown,
            needs_fidelity,
            original_tokens,
            extracted_tokens,
            ..PrunedResult::default()
        })
    }

    fn document_base(document: &Html, fallback: &str) -> String {
        // An invalid first href falls back to the response URL. Later bases
        // never override it. Inert template contents are not document bases.
        document
            .root_element()
            .descendants()
            .filter_map(scraper::ElementRef::wrap)
            .find(|e| {
                e.value().name() == "base"
                    && e.attr("href").is_some()
                    && !e
                        .ancestors()
                        .filter_map(scraper::ElementRef::wrap)
                        .any(|p| matches!(p.value().name(), "template" | "noscript" | "svg"))
            })
            .and_then(|e| Self::safe_href(e.attr("href")?, fallback))
            .unwrap_or_else(|| fallback.to_owned())
    }

    fn candidates(document: &Html) -> Vec<scraper::ElementRef<'_>> {
        // Rendering can consume a whole subtree at once, but its visible
        // descendants still participate in labels, actions and table ownership.
        document
            .root_element()
            .descendants()
            .filter_map(scraper::ElementRef::wrap)
            .filter(|e| Self::included(*e) && !Self::content_shortcut(*e))
            .collect()
    }

    fn render_markdown(document: &Html, base: &str, plain_tables: bool) -> String {
        let mut raw = String::new();
        Self::walk_tree_with_context(document.tree.root(), &mut raw, plain_tables, base, 0);
        let mut output = String::with_capacity(raw.len());
        let mut fence = None;
        for line in raw.lines() {
            let trimmed = line.trim();
            if let Some(end) = fence {
                if line == end {
                    fence = None;
                }
                output.push_str(line);
            } else if trimmed.is_empty() {
                if output.is_empty() || output.ends_with("\n\n") {
                    continue;
                }
            } else {
                // Preserve indentation on generated list lines, including a
                // code block at the start of an item.
                let item = trimmed.strip_prefix("- ").or_else(|| {
                    let (number, content) = trimmed.split_once(". ")?;
                    number.parse::<i64>().ok().map(|_| content)
                });
                let content = item.unwrap_or(trimmed);
                if content.starts_with("```") && content.bytes().all(|b| b == b'`') {
                    fence = Some(content);
                }
                output.push_str(if item.is_some() {
                    line.trim_end()
                } else {
                    trimmed
                });
            }
            output.push('\n');
        }
        output.truncate(output.trim_end().len());
        output
    }

    fn extract(
        html_str: &str,
        base_url: &str,
        static_actions: bool,
        token_metrics: Option<&TokenCounter>,
    ) -> Result<PrunedResult, String> {
        let document = Self::parse_document(html_str)?;
        Self::extract_document(html_str, base_url, static_actions, token_metrics, document)
    }

    // The original response remains the denominator for token and character metrics.
    fn extract_document(
        html_str: &str,
        base_url: &str,
        static_actions: bool,
        token_metrics: Option<&TokenCounter>,
        document: Html,
    ) -> Result<PrunedResult, String> {
        let original_chars = html_str.chars().count();
        let node_count = Self::validate_document(html_str, &document)?;

        // 1. Extract Title
        let title_selector = Selector::parse("title").map_err(|_| "PARSER_ERROR")?;
        let title = document
            .select(&title_selector)
            .find(|element| Self::included(*element))
            .map(|t| t.text().collect::<String>().trim().to_string())
            .unwrap_or_else(|| "Untitled Page".to_string());

        let (needs_fidelity, reasons) = Self::static_signals(&document, static_actions);
        let embedded_content_inaccessible = document
            .select(&Selector::parse("iframe,embed,object").map_err(|_| "PARSER_ERROR")?)
            .filter(|element| Self::included(*element))
            .count();
        let landmarks = Self::landmarks(&document);
        let language_regions = Self::language_regions(&document);
        let root = document.root_element();
        let document_info = DocumentInfo {
            language: root
                .value()
                .attr("lang")
                .unwrap_or("")
                .chars()
                .take(128)
                .collect(),
            direction: root
                .value()
                .attr("dir")
                .unwrap_or("")
                .chars()
                .take(8)
                .collect(),
        };
        let base = Self::document_base(&document, base_url);
        let candidates = Self::candidates(&document);
        let markdown = Self::render_markdown(&document, &base, false);
        let tables = tables::extract(&candidates);

        let mut actions = Vec::new();
        if static_actions {
            // Build label indexes once; never scan the full document for each control.
            let mut ids = std::collections::HashMap::new();
            let mut exempt_legends = std::collections::HashSet::new();
            let mut labels: std::collections::HashMap<String, Vec<String>> =
                std::collections::HashMap::new();
            for element in candidates.iter().copied() {
                if let Some(id) = element.value().attr("id") {
                    ids.entry(id.to_string()).or_insert(element);
                }
                if element.value().name() == "fieldset" && element.attr("disabled").is_some() {
                    // Inspect the original children once. A hidden first legend
                    // still occupies the exemption for this fieldset.
                    if let Some(legend) = element
                        .child_elements()
                        .find(|e| e.value().name() == "legend")
                    {
                        exempt_legends.insert(legend.id());
                    }
                }
                if element.value().name() == "label" {
                    if let Some(target) = element.value().attr("for") {
                        labels
                            .entry(target.to_string())
                            .or_default()
                            .push(Self::label_text(element));
                    }
                }
            }
            // Static candidates are informational; never resolve them into live ordinals.
            let selector = Selector::parse("a[href],button,input,textarea,select,summary,[role=button],[role=link],[role=textbox],[role=checkbox],[role=combobox],[role=radio],[role=switch],[role=menuitem]")
                .map_err(|_| "PARSER_ERROR")?;
            for element in candidates.iter().copied().filter(|e| selector.matches(e)) {
                let val = element.value();
                let tag = val.name().to_string();
                let input_type = val.attr("type").map(str::to_string);
                let href = val.attr("href").and_then(|raw| Self::safe_href(raw, &base));
                let label = Self::accessible_name(element, &ids, &labels);
                let id = actions.len().saturating_add(1);
                actions.push(ActionElement {
                    id,
                    executable: false,
                    tag,
                    attributes: actions::declarations(element, &ids, &label),
                    label,
                    href,
                    input_type,
                    role: val.attr("role").unwrap_or("").to_string(),
                    name: val.attr("name").unwrap_or("").to_string(),
                    disabled: actions::disabled(element, &exempt_legends),
                    required: val.attr("required").is_some(),
                    readonly: val.attr("readonly").is_some(),
                });
            }
        }

        let pruned_chars = markdown.chars().count();
        let metrics = if let Some(tokens) = token_metrics {
            let (original_tokens, extracted_tokens) = tokens.counts(html_str, &markdown)?;
            let token_reduction = if original_tokens > 0 {
                (1.0 - extracted_tokens as f64 / original_tokens as f64) * 100.0
            } else {
                0.0
            };
            let token_reduction = (token_reduction * 100.0).round() / 100.0;
            (
                Some(original_tokens),
                Some(extracted_tokens),
                Some(token_reduction),
                Some("tiktoken-rs/0.12.1:cl100k_base".into()),
            )
        } else {
            (None, None, None, None)
        };
        let reduction_pct = if original_chars > 0 {
            ((1.0 - (pruned_chars as f64 / original_chars as f64)) * 100.0).max(0.0)
        } else {
            0.0
        };

        Ok(PrunedResult {
            title,
            markdown,
            needs_fidelity,
            static_incomplete_reasons: static_actions.then_some(reasons),
            actions,
            tables,
            original_chars,
            pruned_chars,
            character_reduction_pct: (reduction_pct * 100.0).round() / 100.0,
            original_tokens: metrics.0,
            extracted_tokens: metrics.1,
            token_reduction_pct: metrics.2,
            tokenizer: metrics.3,
            limitations: Vec::new(),
            document: document_info,
            landmarks,
            language_regions,
            quality: Quality {
                node_count,
                empty_content: pruned_chars == 0,
                embedded_content_inaccessible,
                visibility_verified: false,
                missing_content_indicators: if embedded_content_inaccessible > 0 {
                    vec!["embedded_content".into()]
                } else {
                    Vec::new()
                },
            },
        })
    }

    fn hidden(value: &scraper::node::Element) -> bool {
        value.attr("hidden").is_some()
            || value.attr("inert").is_some()
            || value.attr("aria-hidden") == Some("true")
            || (value.name() == "input"
                && value
                    .attr("type")
                    .is_some_and(|v| v.eq_ignore_ascii_case("hidden")))
    }

    fn inline_javascript(script: scraper::ElementRef<'_>) -> Option<&str> {
        let element = script.value();
        if element.attr("src").is_some() || element.attr("nomodule").is_some() {
            return None;
        }
        let executable = match element.attr("type") {
            Some(kind) => ["", "module", "text/javascript", "application/javascript"]
                .iter()
                .any(|js| kind.trim().eq_ignore_ascii_case(js)),
            None => element
                .attr("language")
                .is_none_or(|lang| lang.is_empty() || lang.eq_ignore_ascii_case("javascript")),
        };
        if !executable {
            return None;
        }
        script.text().next().map(str::trim_start)
    }

    // Keep strings opaque. Stop on comments, regexes and template literals, whose
    // contents might otherwise look like executable statements.
    fn record_tokens(mut source: &str) -> impl Iterator<Item = &str> {
        std::iter::from_fn(move || {
            source = source.trim_start();
            let mut chars = source.chars();
            let first = chars.next()?;
            let ident = |c: char| c.is_ascii_alphanumeric() || matches!(c, '_' | '$');
            let len = match first {
                '/' | '`' => return None,
                '\'' | '"' => {
                    loop {
                        match chars.next()? {
                            '\\' => {
                                chars.next()?;
                            }
                            c if c == first => break,
                            _ => {}
                        }
                    }
                    source.len() - chars.as_str().len()
                }
                c if ident(c) => source.find(|c| !ident(c)).unwrap_or(source.len()),
                _ => first.len_utf8(),
            };
            let (token, rest) = source.split_at(len);
            source = rest;
            Some(token)
        })
        .fuse()
    }

    // Some sparse listings write records directly into the document without a
    // mount. Require a leading array and an immediate loop over that same binding.
    fn writes_inline_records(source: &str) -> bool {
        if !source.contains("document") || !source.contains("write") {
            return false;
        }
        let mut tokens = Self::record_tokens(source);
        if !matches!(tokens.next(), Some("var" | "let" | "const")) {
            return false;
        }
        let Some(name) = tokens.next() else {
            return false;
        };
        if !tokens.by_ref().take(3).eq(["=", "[", "{"]) {
            return false;
        }
        let mut brackets = 1;
        for token in tokens.by_ref() {
            match token {
                "[" => brackets += 1,
                "]" if brackets == 1 => break,
                "]" => brackets -= 1,
                _ => {}
            }
        }
        if tokens.find(|&t| t != ";") != Some("for")
            || tokens.next() != Some("(")
            || !matches!(tokens.next(), Some("var" | "let" | "const"))
            || tokens.next().is_none()
            || !matches!(tokens.next(), Some("in" | "of"))
            || !tokens.by_ref().take(3).eq([name, ")", "{"])
        {
            return false;
        }
        let mut depth = 1;
        let mut statement_start = true;
        while let Some(token) = tokens.next() {
            match token {
                "{" => depth += 1,
                "}" if depth == 1 => break,
                "}" => depth -= 1,
                "document" if depth == 1 && statement_start => {
                    return tokens.take(3).eq([".", "write", "("]);
                }
                _ => {}
            }
            statement_start = token == ";";
        }
        false
    }

    // Only recognize a leading, literal DOM assignment. Searching the script body
    // would also match examples in strings, comments and deferred callbacks.
    fn literal_write_target(source: &str) -> Option<&str> {
        fn member(s: &str) -> Option<&str> {
            Some(s.trim_start().strip_prefix('.')?.trim_start())
        }
        let code = member(source.strip_prefix("document")?)?;
        let (args, prefix) = if let Some(args) = code.strip_prefix("querySelector") {
            (args, "#")
        } else {
            (code.strip_prefix("getElementById")?, "")
        };
        let args = args.trim_start().strip_prefix('(')?.trim_start();
        let quote @ ('\'' | '"') = args.chars().next()? else {
            return None;
        };
        let (literal, rest) = args.strip_prefix(quote)?.split_once(quote)?;
        let id = literal.strip_prefix(prefix)?;
        let property = member(rest.trim_start().strip_prefix(')')?)?;
        let tail = property
            .strip_prefix("innerHTML")
            .or_else(|| property.strip_prefix("textContent"))?;
        let rhs = tail.trim_start().strip_prefix('=')?.trim_start();
        (!rhs.is_empty() && !rhs.starts_with(['=', '>', ';'])).then_some(id)
    }

    fn empty_visible_mount(node: ego_tree::NodeRef<'_, scraper::Node>) -> bool {
        // The walk already skips hidden/inert subtrees. Check explicit inline
        // hiding only on matched mounts, without trying to compute CSS layout.
        let hidden = std::iter::once(node)
            .chain(node.ancestors())
            .filter_map(|n| n.value().as_element()?.attr("style"))
            .flat_map(|style| style.split(';'))
            .filter_map(|rule| rule.split_once(':'))
            .any(|(key, value)| {
                let key = key.trim();
                let value = value.split('!').next().unwrap_or_default().trim();
                (key.eq_ignore_ascii_case("display") && value.eq_ignore_ascii_case("none"))
                    || (key.eq_ignore_ascii_case("visibility")
                        && value.eq_ignore_ascii_case("hidden"))
            });
        !hidden
            && node.children().all(|child| match child.value() {
                scraper::Node::Text(t) => t.trim().is_empty(),
                scraper::Node::Comment(_) => true,
                _ => false,
            })
    }

    fn static_signals(document: &Html, static_page: bool) -> (bool, Vec<String>) {
        const SHELL_WORD_LIMIT: usize = 30;
        const MOUNT_IDS: [&str; 3] = ["app", "root", "__next"];
        const RESERVED: &[&str] = &[
            "font-face",
            "font-face-src",
            "font-face-uri",
            "font-face-format",
            "font-face-name",
            "missing-glyph",
            "color-profile",
            "annotation-xml",
        ];
        let mut text = String::new();
        let mut words = 0;
        let (mut mount, mut iframe, mut custom, mut shadow) = (false, false, false, false);
        // A module can precede its target. Match by ID regardless of document order.
        let mount_index = |id: &str| MOUNT_IDS.iter().position(|&key| key == id);
        let mut targets = [None; MOUNT_IDS.len()];
        let mut written = [false; MOUNT_IDS.len()];
        let mut record_write = false;
        let mut pending = pending::Pending::default();
        let mut busy = false;
        let mut stack = vec![(document.tree.root(), false)];
        while let Some((node, mut noscript)) = stack.pop() {
            if let scraper::node::Node::Element(value) = node.value() {
                let name = value.name();
                if Self::hidden(value) || matches!(name, "style" | "svg" | "path" | "meta" | "link")
                {
                    continue;
                }
                if name == "script" {
                    if static_page && !noscript {
                        if let Some(source) =
                            scraper::ElementRef::wrap(node).and_then(Self::inline_javascript)
                        {
                            pending.script(source);
                            if let Some(i) =
                                Self::literal_write_target(source).and_then(mount_index)
                            {
                                written[i] = true;
                            } else if words < SHELL_WORD_LIMIT && !record_write {
                                record_write = Self::writes_inline_records(source);
                            }
                        }
                    }
                    continue;
                }
                if name == "template" {
                    shadow |= !noscript
                        && (value.attr("shadowrootmode").is_some()
                            || value.attr("shadowroot").is_some());
                    continue;
                }
                noscript |= name == "noscript";
                if !noscript {
                    if let Some(i) = value.attr("id").and_then(mount_index) {
                        mount = true;
                        // Both DOM lookups select the first matching element.
                        targets[i].get_or_insert(node);
                    }
                    mount |= name == "app-root"
                        || value.attr("ng-version").is_some()
                        || value.attr("data-v-app").is_some();
                    iframe |= name == "iframe"
                        && (value.attr("src").is_some() || value.attr("srcdoc").is_some());
                    custom |= name.contains('-') && !RESERVED.contains(&name);
                    if static_page && !busy && !value.attrs.is_empty() {
                        busy = value
                            .attr("aria-busy")
                            .is_some_and(|v| v.eq_ignore_ascii_case("true"));
                    }
                }
            }
            if let scraper::node::Node::Text(value) = node.value() {
                text.push_str(value);
                text.push(' ');
                if !noscript {
                    words += value.split_whitespace().count();
                }
            }
            stack.extend(node.children().rev().map(|child| (child, noscript)));
        }
        let text = text
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_lowercase();
        let notice = [
            "you need to enable javascript",
            "please enable javascript",
            "please enable js",
        ]
        .iter()
        .any(|phrase| text.contains(phrase));
        let partial_shell = targets
            .into_iter()
            .zip(written)
            .any(|(target, assigned)| assigned && target.is_some_and(Self::empty_visible_mount));
        let shell = ((mount || record_write) && words < SHELL_WORD_LIMIT) || partial_shell;
        let reasons = [
            ("javascript_notice", notice),
            ("javascript_shell", shell),
            ("iframe", iframe),
            ("custom_element", custom),
            ("declarative_shadow", shadow),
            (
                "pending_content",
                !shell && (busy || pending.unresolved(document)),
            ),
        ]
        .into_iter()
        .filter(|(_, found)| *found)
        .map(|(code, _)| code.to_owned())
        .collect();
        (notice || shell, reasons)
    }

    fn included(element: scraper::ElementRef<'_>) -> bool {
        for node in std::iter::once(element)
            .chain(element.ancestors().filter_map(scraper::ElementRef::wrap))
        {
            let value = node.value();
            if Self::hidden(value)
                || matches!(
                    value.name(),
                    "script"
                        | "style"
                        | "noscript"
                        | "template"
                        | "svg"
                        | "path"
                        | "meta"
                        | "link"
                        | "header-nav"
                        | "ad"
                )
            {
                return false;
            }
        }
        true
    }

    fn safe_href(raw: &str, base: &str) -> Option<String> {
        let mut url = if base.is_empty() {
            Url::parse(raw).ok()?
        } else {
            Url::options()
                .base_url(Url::parse(base).ok().as_ref())
                .parse(raw)
                .ok()?
        };
        if !matches!(url.scheme(), "http" | "https") {
            return None;
        }
        url.set_username("").ok()?;
        url.set_password(None).ok()?;
        url.set_query(None);
        url.set_fragment(None);
        Some(url.to_string())
    }

    // Only drop same-document shortcuts. Keep article text, ordinary navigation
    // and links to other pages even if their labels use the same words.
    fn content_shortcut(element: scraper::ElementRef<'_>) -> bool {
        if element.value().name() != "a"
            || !element.attr("href").is_some_and(|href| {
                href.trim()
                    .strip_prefix('#')
                    .is_some_and(|id| !id.is_empty())
            })
        {
            return false;
        }
        let label = element
            .text()
            .flat_map(str::split_whitespace)
            .take(5)
            .collect::<Vec<_>>()
            .join(" ");
        matches!(
            label.to_ascii_lowercase().as_str(),
            "skip to content" | "skip to main content" | "jump to content" | "jump to main content"
        )
    }

    // Visit each subtree once, skipping the same non-content elements as the
    // Markdown walker. ElementRef::text() alone also returns scripts and CSS.
    fn visible_text<'a>(element: scraper::ElementRef<'a>, parts: &mut Vec<&'a str>) {
        if !Self::included(element)
            || matches!(element.value().name(), "input" | "textarea" | "select")
            || Self::content_shortcut(element)
        {
            return;
        }
        for node in element.children() {
            if let scraper::node::Node::Text(text) = node.value() {
                parts.push(text);
            } else if let Some(child) = scraper::ElementRef::wrap(node) {
                Self::visible_text(child, parts);
            }
        }
    }

    fn label_text(element: scraper::ElementRef<'_>) -> String {
        let mut parts = Vec::new();
        Self::visible_text(element, &mut parts);
        parts
            .into_iter()
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .collect::<Vec<_>>()
            .join(" ")
    }

    fn link_label<'a>(element: scraper::ElementRef<'a>, text: &'a str) -> &'a str {
        if element.value().name() == "a" && (text.ends_with("...") || text.ends_with('…')) {
            if let Some(title) = element
                .attr("title")
                .map(str::trim)
                .filter(|s| !s.is_empty())
            {
                return title;
            }
        }
        text
    }

    fn accessible_name(
        element: scraper::ElementRef<'_>,
        ids: &std::collections::HashMap<String, scraper::ElementRef<'_>>,
        labels: &std::collections::HashMap<String, Vec<String>>,
    ) -> String {
        let val = element.value();
        if let Some(ids_attr) = val.attr("aria-labelledby") {
            let labels = ids_attr
                .split_whitespace()
                .filter_map(|id| ids.get(id))
                .map(|node| Self::label_text(*node))
                .collect::<Vec<_>>()
                .join(" ");
            if !labels.trim().is_empty() {
                return labels.trim().to_owned();
            }
        }
        if let Some(label) = val.attr("aria-label").filter(|s| !s.trim().is_empty()) {
            return label.trim().to_string();
        }
        if let Some(id) = val.attr("id") {
            if let Some(label) = labels.get(id) {
                let label = label.join(" ");
                if !label.is_empty() {
                    return label;
                }
            }
        }
        if let Some(label) = element
            .ancestors()
            .filter_map(scraper::ElementRef::wrap)
            .find(|node| node.value().name() == "label")
        {
            let text = Self::label_text(label);
            if !text.is_empty() {
                return text;
            }
        }
        let text = if matches!(val.name(), "input" | "textarea" | "select") {
            String::new()
        } else {
            let mut parts = Vec::new();
            for node in element.descendants() {
                if let scraper::node::Node::Text(value) = node.value() {
                    if !value.trim().is_empty() {
                        let hidden =
                            node.ancestors()
                                .filter_map(scraper::ElementRef::wrap)
                                .any(|parent| {
                                    let value = parent.value();
                                    Self::hidden(value)
                                        || matches!(
                                            value.name(),
                                            "script"
                                                | "style"
                                                | "noscript"
                                                | "template"
                                                | "svg"
                                                | "path"
                                                | "meta"
                                                | "link"
                                                | "header-nav"
                                                | "ad"
                                        )
                                });
                        if !hidden
                            && !node.ancestors().filter_map(scraper::ElementRef::wrap).any(
                                |parent| {
                                    matches!(parent.value().name(), "input" | "textarea" | "select")
                                },
                            )
                        {
                            parts.push(value.trim().to_string());
                        }
                    }
                }
            }
            parts.join(" ")
        };
        if !text.is_empty() {
            return Self::link_label(element, &text).to_owned();
        }
        let images = element
            .descendants()
            .filter_map(scraper::ElementRef::wrap)
            .filter(|node| node.value().name() == "img" && Self::included(*node))
            .filter_map(|node| node.value().attr("alt"))
            .collect::<Vec<_>>()
            .join(" ");
        if !images.is_empty() {
            return images;
        }
        if val.name() == "a" && element.text().collect::<String>().trim().is_empty() {
            if let Some(title) = val.attr("title") {
                return title.to_string();
            }
        }
        val.attr("alt")
            .or_else(|| val.attr("placeholder"))
            .or_else(|| val.attr("title"))
            .unwrap_or("")
            .to_string()
    }

    fn validate_tree(document: &Html) -> Result<(), String> {
        let mut stack = vec![(document.tree.root(), 0usize)];
        let mut nodes = 0;
        while let Some((node, depth)) = stack.pop() {
            nodes += 1;
            if nodes > MAX_HTML_NODES || depth > 128 {
                return Err("HTML_LIMIT_EXCEEDED".into());
            }
            stack.extend(node.children().map(|n| (n, depth + 1)));
        }

        Ok(())
    }

    fn landmarks(document: &Html) -> Vec<Landmark> {
        let selector = Selector::parse("*").expect("valid selector");
        document
            .select(&selector)
            .filter(|node| Self::included(*node))
            .filter_map(|node| {
                let value = node.value();
                let semantic = match value.name() {
                    "main" => Some("main"),
                    "nav" => Some("navigation"),
                    "aside" => Some("complementary"),
                    "dialog" => Some("dialog"),
                    "search" => Some("search"),
                    _ => None,
                };
                let role = value.attr("role").or(semantic).unwrap_or("");
                if !matches!(
                    role,
                    "main"
                        | "navigation"
                        | "complementary"
                        | "dialog"
                        | "search"
                        | "banner"
                        | "contentinfo"
                ) {
                    return None;
                }
                Some(Landmark {
                    role: role.into(),
                    label: value
                        .attr("aria-label")
                        .map(str::to_string)
                        .unwrap_or_else(|| {
                            value
                                .attr("aria-labelledby")
                                .unwrap_or("")
                                .split_whitespace()
                                .filter_map(|id| {
                                    let selector = Selector::parse(&format!(
                                        "[id=\"{}\"]",
                                        id.replace('\"', "\\\"")
                                    ))
                                    .ok()?;
                                    document.select(&selector).next().map(Self::label_text)
                                })
                                .collect::<Vec<_>>()
                                .join(" ")
                        }),
                })
            })
            .collect()
    }

    fn language_regions(document: &Html) -> Vec<LanguageRegion> {
        let selector = Selector::parse("p,span,section,article,div").expect("valid selector");
        document
            .select(&selector)
            .filter(|node| Self::included(*node))
            .filter_map(|node| {
                let language = node.value().attr("lang").unwrap_or("");
                let direction = node.value().attr("dir").unwrap_or("");
                if language.is_empty() && direction.is_empty() {
                    return None;
                }
                let text = Self::label_text(node);
                let text = text.split_whitespace().collect::<Vec<_>>().join(" ");
                Some(LanguageRegion {
                    language: language.chars().take(128).collect(),
                    direction: direction.chars().take(8).collect(),
                    text: text.chars().take(4096).collect(),
                })
            })
            .take(256)
            .collect()
    }

    fn write_list(
        element: scraper::ElementRef<'_>,
        out: &mut String,
        plain_tables: bool,
        base: &str,
        depth: usize,
    ) {
        let items = || {
            element
                .child_elements()
                .filter(|e| e.value().name() == "li" && Self::included(*e))
        };
        let ordered = element.value().name() == "ol";
        let reverse = ordered && element.attr("reversed").is_some();
        let start = if reverse { items().count() as i64 } else { 1 };
        let mut ordinal = element
            .attr("start")
            .and_then(|s| s.trim().parse::<i32>().ok())
            .map(i64::from)
            .unwrap_or(start);
        out.push('\n');
        for item in items() {
            if let Some(value) = item
                .attr("value")
                .and_then(|s| s.trim().parse::<i32>().ok())
            {
                ordinal = i64::from(value);
            }
            let mut content = String::new();
            for child in item.children() {
                Self::walk_tree_with_context(child, &mut content, plain_tables, base, depth + 1);
            }
            if !content.trim().is_empty() {
                let marker = if ordered {
                    format!("{ordinal}. ")
                } else {
                    "- ".to_owned()
                };
                out.push_str(&"  ".repeat(depth));
                out.push_str(&marker);
                out.push_str(content.trim());
                out.push('\n');
            }
            ordinal += if reverse { -1 } else { 1 };
        }
    }

    fn walk_tree_with_context(
        node: ego_tree::NodeRef<'_, scraper::node::Node>,
        out: &mut String,
        plain_tables: bool,
        base: &str,
        depth: usize,
    ) {
        match node.value() {
            scraper::node::Node::Text(text) => {
                if depth > 0 && text.contains('\n') {
                    // Source indentation between inline elements is not a list break.
                    if text.starts_with(char::is_whitespace) {
                        out.push(' ');
                    }
                    out.push_str(&text.split_whitespace().collect::<Vec<_>>().join(" "));
                    if !text.trim().is_empty() && text.ends_with(char::is_whitespace) {
                        out.push(' ');
                    }
                } else {
                    out.push_str(text);
                }
            }
            scraper::node::Node::Element(elem) => {
                let tag = elem.name();
                let element = scraper::ElementRef::wrap(node).expect("element node");
                if !Self::included(element) {
                    return;
                }
                if plain_tables && tag == "table" {
                    markdown::write_table(element, out, base, depth);
                    return;
                }
                if tag == "img" {
                    let alt = elem.attr("alt").unwrap_or("");
                    let src = elem
                        .attr("src")
                        .and_then(|value| Self::safe_href(value, base))
                        .unwrap_or_default();
                    out.push_str(&format!("![{alt}]({src})"));
                    return;
                }
                if tag == "input" {
                    let kind = elem.attr("type").unwrap_or("text");
                    let label = elem
                        .attr("aria-label")
                        .or_else(|| elem.attr("placeholder"))
                        .unwrap_or("");
                    let checked = if elem.attr("checked").is_some() {
                        " checked"
                    } else {
                        ""
                    };
                    out.push_str(&format!("[input {kind} {label}{checked}]"));
                    return;
                }
                if tag == "textarea" {
                    out.push_str("[textarea: value omitted]");
                    return;
                }
                if matches!(tag, "iframe" | "embed" | "object") {
                    out.push_str("\n[Embedded content inaccessible: ");
                    let label = elem
                        .attr("title")
                        .or_else(|| elem.attr("aria-label"))
                        .unwrap_or(tag);
                    let raw = elem.attr("src").or_else(|| elem.attr("data")).unwrap_or("");
                    let destination = if raw.is_empty() {
                        String::new()
                    } else {
                        Self::safe_href(raw, base)
                            .unwrap_or_else(|| "[unsupported destination]".into())
                    };
                    out.push_str(label);
                    out.push(' ');
                    out.push_str(&destination);
                    out.push_str("]\n");
                    return;
                }
                let is_heading = matches!(tag, "h1" | "h2" | "h3" | "h4" | "h5" | "h6");
                if tag == "a" {
                    if Self::content_shortcut(element) {
                        return;
                    }
                    let href = elem
                        .attr("href")
                        .and_then(|raw| Self::safe_href(raw, base))
                        .unwrap_or_default();
                    let text = Self::label_text(element);
                    let label = Self::link_label(element, &text);
                    out.push_str(&format!("[{label}]({href})"));
                    return;
                }
                if tag == "br" {
                    out.push('\n');
                    return;
                }
                if matches!(tag, "pre" | "code") {
                    let mut parts = Vec::new();
                    Self::visible_text(element, &mut parts);
                    let text = parts.concat();
                    if tag == "pre" || text.contains('\n') || text.trim() != text {
                        // A literal fence in the source must not end the code block.
                        let longest = text
                            .lines()
                            .map(|s| s.trim_start().bytes().take_while(|&b| b == b'`').count())
                            .max()
                            .unwrap_or(0);
                        let fence = "`".repeat(3.max(longest + 1));
                        out.push_str(&format!("\n{fence}\n{text}"));
                        if !text.ends_with('\n') {
                            out.push('\n');
                        }
                        out.push_str(&format!("{fence}\n"));
                    } else {
                        out.push_str(&text);
                    }
                    return;
                }
                if matches!(tag, "ul" | "ol") {
                    Self::write_list(element, out, plain_tables, base, depth);
                    return;
                }
                let mut inner = String::new();
                for child in node.children() {
                    Self::walk_tree_with_context(
                        child,
                        &mut inner,
                        plain_tables,
                        base,
                        depth + usize::from(tag == "li"),
                    );
                }
                if is_heading {
                    out.push_str(&format!(
                        "\n\n{} {}\n\n",
                        "#".repeat(tag[1..].parse::<usize>().unwrap_or(1)),
                        inner.trim()
                    ));
                } else if tag == "p" || tag == "blockquote" {
                    out.push_str(&format!("\n{}\n", inner.trim()));
                } else if tag == "li" {
                    out.push_str(&format!(
                        "\n{}- {}\n",
                        "  ".repeat(depth.saturating_sub(1)),
                        inner.trim()
                    ));
                } else if tag == "td" || tag == "th" {
                    out.push_str(&format!(" {} |", inner.trim().replace('|', "\\|")));
                } else if tag == "tr" {
                    out.push_str(&format!("\n|{}\n", inner));
                } else if matches!(
                    tag,
                    "div"
                        | "main"
                        | "section"
                        | "article"
                        | "table"
                        | "nav"
                        | "dialog"
                        | "header"
                        | "footer"
                ) {
                    out.push_str(&format!("\n{}\n", inner.trim()));
                } else {
                    out.push_str(&inner);
                }
            }
            _ => {
                for child in node.children() {
                    Self::walk_tree_with_context(child, out, plain_tables, base, depth);
                }
            }
        }
    }
}

#[cfg(test)]
#[path = "../../tests/rust_pruner.rs"]
mod tests;
