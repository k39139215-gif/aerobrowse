use crate::tokenizer::TokenCounter;
use scraper::{Html, Selector};
use serde::{Deserialize, Serialize};
use url::Url;

mod markdown;
#[cfg(all(feature = "native-js", target_os = "linux"))]
pub(crate) mod mount;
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
    pub fn prune(html_str: &str, _base_url: &str) -> Result<PrunedResult, String> {
        Self::prune_with_tokens(html_str, _base_url, &TokenCounter::Full)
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
        let markdown = Self::render_markdown(&document, base_url, None);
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

    fn render_markdown<'a>(
        document: &'a Html,
        base_url: &str,
        candidates: Option<&mut Vec<scraper::ElementRef<'a>>>,
    ) -> String {
        let mut raw_markdown = String::new();
        Self::walk_tree_with_context(
            document.tree.root(),
            &mut raw_markdown,
            candidates,
            base_url,
            0,
        );
        // Normalize whitespace and multiple newlines
        let normalized_lines = raw_markdown
            .lines()
            .map(str::trim)
            .collect::<Vec<_>>()
            .join("\n");
        let mut markdown = normalized_lines.trim().to_string();
        while markdown.contains("\n\n\n") {
            markdown = markdown.replace("\n\n\n", "\n\n");
        }

        markdown
    }

    fn extract(
        html_str: &str,
        _base_url: &str,
        static_actions: bool,
        token_metrics: Option<&TokenCounter>,
    ) -> Result<PrunedResult, String> {
        let document = Self::parse_document(html_str)?;
        Self::extract_document(html_str, _base_url, static_actions, token_metrics, document)
    }

    // The original response remains the denominator for token and character metrics.
    fn extract_document(
        html_str: &str,
        _base_url: &str,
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
        let mut candidates = Vec::new();
        let markdown = Self::render_markdown(&document, _base_url, Some(&mut candidates));
        let tables = tables::extract(&candidates);

        let mut actions = Vec::new();
        if static_actions {
            // Build label indexes once; never scan the full document for each control.
            let mut ids = std::collections::HashMap::new();
            let mut labels: std::collections::HashMap<String, Vec<String>> =
                std::collections::HashMap::new();
            for element in candidates.iter().copied() {
                if let Some(id) = element.value().attr("id") {
                    ids.entry(id.to_string()).or_insert(element);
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
                if !Self::included(element) {
                    continue;
                }
                let val = element.value();
                let tag = val.name().to_string();
                let input_type = val.attr("type").map(str::to_string);
                let href = val
                    .attr("href")
                    .and_then(|raw| Self::safe_href(raw, _base_url));
                let label = Self::accessible_name(element, &ids, &labels);
                let id = actions.len().saturating_add(1);
                actions.push(ActionElement {
                    id,
                    executable: false,
                    tag,
                    label,
                    href,
                    input_type,
                    role: val.attr("role").unwrap_or("").to_string(),
                    name: val.attr("name").unwrap_or("").to_string(),
                    disabled: val.attr("disabled").is_some()
                        || val.attr("aria-disabled") == Some("true"),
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

    fn accessible_name(
        element: scraper::ElementRef<'_>,
        ids: &std::collections::HashMap<String, scraper::ElementRef<'_>>,
        labels: &std::collections::HashMap<String, Vec<String>>,
    ) -> String {
        let val = element.value();
        if let Some(label) = val.attr("aria-label").filter(|s| !s.trim().is_empty()) {
            return label.trim().to_string();
        }
        if let Some(ids_attr) = val.attr("aria-labelledby") {
            let labels = ids_attr
                .split_whitespace()
                .filter_map(|id| ids.get(id))
                .map(|node| Self::label_text(*node))
                .collect::<Vec<_>>()
                .join(" ");
            if !labels.is_empty() {
                return labels;
            }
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
            return text;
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

    #[cfg(test)]
    fn walk_tree<'a>(
        node: ego_tree::NodeRef<'a, scraper::node::Node>,
        out: &mut String,
        candidates: &mut Vec<scraper::ElementRef<'a>>,
    ) {
        Self::walk_tree_with_context(node, out, Some(candidates), "", 0);
    }

    fn walk_tree_with_context<'a>(
        node: ego_tree::NodeRef<'a, scraper::node::Node>,
        out: &mut String,
        mut candidates: Option<&mut Vec<scraper::ElementRef<'a>>>,
        base: &str,
        depth: usize,
    ) {
        match node.value() {
            scraper::node::Node::Text(text) => {
                out.push_str(text);
            }
            scraper::node::Node::Element(elem) => {
                let tag = elem.name();
                let element = scraper::ElementRef::wrap(node).expect("element node");
                if !Self::included(element) {
                    return;
                }
                if let Some(nodes) = &mut candidates {
                    nodes.push(element);
                } else if tag == "table" {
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
                    let label = elem.attr("title").unwrap_or("");
                    let href = elem
                        .attr("href")
                        .and_then(|raw| Self::safe_href(raw, base))
                        .unwrap_or_default();
                    let text = Self::label_text(element);
                    let label = if text.ends_with("...") || text.ends_with('…') {
                        label
                    } else {
                        &text
                    };
                    out.push_str(&format!("[{label}]({href})"));
                    return;
                }
                if tag == "br" {
                    out.push('\n');
                    return;
                }
                if tag == "pre" {
                    let mut parts = Vec::new();
                    Self::visible_text(element, &mut parts);
                    let text = parts.concat();
                    out.push_str(&format!("\n```\n{}\n```\n", text.trim()));
                    return;
                }
                if tag == "ul" || tag == "ol" {
                    let items = node
                        .children()
                        .filter_map(scraper::ElementRef::wrap)
                        .filter(|child| child.value().name() == "li")
                        .collect::<Vec<_>>();
                    let reverse = tag == "ol" && elem.attr("reversed").is_some();
                    let mut ordinal = elem
                        .attr("start")
                        .and_then(|value| value.parse::<i32>().ok())
                        .unwrap_or(if reverse { items.len() as i32 } else { 1 });
                    for item in items {
                        ordinal = item
                            .value()
                            .attr("value")
                            .and_then(|value| value.parse().ok())
                            .unwrap_or(ordinal);
                        let marker = if tag == "ol" {
                            format!("{ordinal}. ")
                        } else {
                            "- ".to_string()
                        };
                        let text = Self::label_text(item);
                        if !text.is_empty() {
                            out.push_str(&format!("\n{}{}{}\n", "  ".repeat(depth), marker, text));
                        }
                        ordinal += if reverse { -1 } else { 1 };
                    }
                    return;
                }
                let mut inner = String::new();
                for child in node.children() {
                    Self::walk_tree_with_context(
                        child,
                        &mut inner,
                        candidates.as_deref_mut(),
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
                    Self::walk_tree_with_context(
                        child,
                        out,
                        candidates.as_deref_mut(),
                        base,
                        depth,
                    );
                }
            }
        }
    }
}

#[cfg(test)]
#[path = "../../tests/rust_pruner.rs"]
mod tests;
