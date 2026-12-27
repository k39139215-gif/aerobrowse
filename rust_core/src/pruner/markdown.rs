//! Plain Markdown only. Structured snapshots use the original renderer and exact node count.
use super::{source_nodes, SemanticPruner, MAX_HTML_NODES};
use scraper::{ElementRef, Html, Node};

pub(super) fn parse(html: &str) -> Result<Html, String> {
    let document = SemanticPruner::parse_document(html)?;
    SemanticPruner::validate_tree(&document)?;
    // Each tag, comment or doctype consumes at least one literal '<'. With n such
    // tokens there are at most n + 1 text runs, plus the document root. Only
    // tokenize a second time when the bound cannot prove the source fits.
    let starts = html.bytes().filter(|&b| b == b'<').count();
    if 2 * starts + 2 > MAX_HTML_NODES {
        source_nodes::count(html)?;
    }
    Ok(document)
}

pub(super) fn needs_fidelity(document: &Html) -> bool {
    // Plain output needs only the routing decision. All three notices contain
    // "enable", and static_signals joins decoded text nodes with spaces. Scan
    // for possible markers before normalizing all the text of a large document.
    let possible = document.tree.values().any(|node| match node {
        Node::Element(elem) => {
            matches!(elem.name(), "app-root" | "script")
                || elem
                    .attrs()
                    .any(|(name, _)| matches!(name, "id" | "ng-version" | "data-v-app"))
        }
        Node::Text(text) => text
            .as_bytes()
            .windows(6)
            .any(|s| s.eq_ignore_ascii_case(b"enable")),
        _ => false,
    });
    possible && SemanticPruner::static_signals(document, true).0
}

fn visible(element: &ElementRef<'_>) -> bool {
    let value = element.value();
    value.attrs.is_empty() || !SemanticPruner::hidden(value)
}

fn write_cell(text: &str, out: &mut String) {
    let text = text.trim();
    if !text.contains(['|', '\n', '\r']) {
        out.push_str(text);
        return;
    }
    for (i, line) in text.lines().enumerate() {
        if i > 0 {
            out.push_str("<br>");
        }
        // Nested tables have already escaped their own pipes. Keep this operation
        // idempotent when folding a nested table into a single outer cell.
        let mut escaped = false;
        for ch in line.trim().chars() {
            if ch == '|' && !escaped {
                out.push('\\');
            }
            out.push(ch);
            escaped = ch == '\\' && !escaped;
        }
    }
}

fn for_each_row(table: ElementRef<'_>, mut visit: impl FnMut(ElementRef<'_>, bool)) {
    for part in table.child_elements().filter(visible) {
        match part.value().name() {
            "tr" => visit(part, false),
            section @ ("thead" | "tbody" | "tfoot") => {
                for row in part.child_elements().filter(visible) {
                    if row.value().name() == "tr" {
                        visit(row, section == "thead");
                    }
                }
            }
            _ => {}
        }
    }
}

pub(super) fn write_table(table: ElementRef<'_>, out: &mut String, base: &str, depth: usize) {
    out.push_str("\n\n");
    for caption in table
        .child_elements()
        .filter(|c| c.value().name() == "caption" && visible(c))
    {
        SemanticPruner::walk_tree_with_context(*caption, out, None, base, depth);
        out.push_str("\n\n");
    }
    let start = out.len();
    let mut width = 0;
    let mut header = None;
    let mut scratch = String::new();
    for_each_row(table, |row, mut heading| {
        let mut columns = 0;
        for cell in row.child_elements().filter(visible) {
            let tag = cell.value().name();
            if !matches!(tag, "td" | "th") {
                continue;
            }
            if columns == 0 {
                out.push('|');
            }
            columns += 1;
            heading |= tag == "th"
                && !cell.attr("scope").is_some_and(|scope| {
                    scope.eq_ignore_ascii_case("row") || scope.eq_ignore_ascii_case("rowgroup")
                });
            out.push(' ');
            // The entire path from the table through this cell is already visible.
            // Borrow plain text directly, reusing one buffer for rich cells.
            if let Some(text) = cell
                .first_child()
                .filter(|child| child.next_sibling().is_none())
                .and_then(|child| child.value().as_text())
            {
                write_cell(text, out);
            } else {
                scratch.clear();
                for child in cell.children() {
                    SemanticPruner::walk_tree_with_context(child, &mut scratch, None, base, depth);
                }
                write_cell(&scratch, out);
            }
            out.push_str(" |");
        }
        if columns > 0 {
            out.push('\n');
            if width == 0 && heading {
                header = Some((out.len() - 1, columns));
            }
            width = width.max(columns);
        }
    });
    if width == 0 {
        return;
    }
    // GFM discards body cells beyond the header width. Widen just the header
    // for ragged rows and synthesize an empty one for data-only tables.
    let mut separator = String::with_capacity(9 * width + 4);
    let (insert, columns) = header.unwrap_or((start, 0));
    if header.is_none() {
        separator.push('|');
    }
    for _ in columns..width {
        separator.push_str("  |");
    }
    separator.push_str("\n|");
    for _ in 0..width {
        separator.push_str(" --- |");
    }
    if header.is_none() {
        separator.push('\n');
    }
    out.insert_str(insert, &separator);
    out.push('\n');
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tokenizer::TokenCounter;
    use std::fmt::Write;

    fn markdown(html: &str) -> String {
        let page = SemanticPruner::prune_markdown(html, "https://example.org/", None).unwrap();
        assert!(page.tables.is_empty() && page.actions.is_empty());
        assert!(page.original_tokens.is_none() && page.extracted_tokens.is_none());
        page.markdown
    }

    #[test]
    fn routing_matches_the_full_pruner_for_notices_and_mounts() {
        for html in [
            "<p>You need to <b>ENABLE</b> JavaScript</p>",
            "<noscript>Please en&#97;ble JS</noscript>",
            "<p hidden>Please enable JavaScript</p><p>Visible</p>",
            "<app-root></app-root>",
            "<main ng-version='17'></main>",
            "<div data-v-app></div>",
            "<div ID='&#114;oot'></div>",
            "<main>Ordinary text without scripts</main>",
        ] {
            let doc = parse(html).unwrap();
            assert_eq!(
                needs_fidelity(&doc),
                SemanticPruner::static_signals(&doc, true).0,
                "{html}"
            );
        }
    }

    #[test]
    fn every_order_has_six_cells_and_no_blank_line_breaks_the_table() {
        let mut html = String::from("<table><thead><tr><th>Order<th>Region<th>Quantity<th>Currency<th>Amount<th>Stage</thead><tbody>");
        for i in 1..=1000 {
            write!(html, "<tr data-key='{i:04}'><td>PO-{i:04}</td><td>NY</td><td>{i}</td><td>USD</td><td>{i}.00</td><td>paid</td></tr>").unwrap();
        }
        html.push_str("</tbody></table>");
        let text = markdown(&html);
        let mut rows = text.lines();
        assert_eq!(
            rows.next(),
            Some("| Order | Region | Quantity | Currency | Amount | Stage |")
        );
        assert_eq!(rows.next(), Some("| --- | --- | --- | --- | --- | --- |"));
        for i in 1..=1000 {
            assert_eq!(
                rows.next().unwrap(),
                format!("| PO-{i:04} | NY | {i} | USD | {i}.00 | paid |")
            );
        }
        assert!(rows.next().is_none());
    }

    #[test]
    fn headerless_ragged_and_multiple_tables_preserve_every_value() {
        let html = "<table><tr><td>first<td>second<tr><td>third</table>\n\
            <table><caption>Report</caption><tr><th>Region<tr><td>East<td>42</table>";
        assert_eq!(markdown(html), "|  |  |\n| --- | --- |\n| first | second |\n| third |\n\nReport\n\n| Region |  |\n| --- | --- |\n| East | 42 |");
        assert_eq!(
            markdown("<table><tr><th scope=row>Cash<td>42</table>"),
            "|  |  |\n| --- | --- |\n| Cash | 42 |"
        );
        assert_eq!(
            markdown("<table><thead><tr><td>Name</thead><tr><td>Sum</table>"),
            "| Name |\n| --- |\n| Sum |"
        );
    }

    #[test]
    fn visible_rich_cells_escape_delimiters_and_keep_nested_rows_inline() {
        let html = r#"<table><thead><tr><th>Name<th>Amount</thead>
            <tbody hidden><tr><td>SECRET</tbody><tbody>
            <tr aria-hidden=true><td>SECRET</tr>
            <tr><td>東京 | 📦<span hidden>SECRET</span><br>Line 2<td inert>SECRET<td><a href="/cash?secret">42</a>
            <tr><td>X<td>7<table><tr><th>Nested<th>Y<tr><td>9<td>3</table>
            </tbody><tfoot><tr><td>End<td></tfoot></table>"#;
        let text = markdown(html);
        assert!(!text.contains("SECRET") && !text.contains("secret"));
        let rows: Vec<_> = text.lines().collect();
        assert_eq!(rows.len(), 5);
        assert_eq!(
            rows[2],
            r"| 東京 \| 📦<br>Line 2 | [42](https://example.org/cash) |"
        );
        assert!(rows[3].contains(r"\| Nested \| Y \|") && rows[3].contains(r"\| 9 \| 3 \|"));
        assert_eq!(rows[4], "| End |  |");
    }

    #[test]
    fn tokens_count_the_final_output_and_structured_markdown_is_unchanged() {
        let html = "<table><tr><th>A<th>B<tr><td>1<td>2</table>";
        let counter = TokenCounter::indexed();
        let page = SemanticPruner::prune_markdown(html, "", Some(&counter)).unwrap();
        assert_eq!(page.markdown, markdown(html));
        let counts = TokenCounter::Full.counts(html, &page.markdown).unwrap();
        assert_eq!(
            (page.original_tokens, page.extracted_tokens),
            (Some(counts.0), Some(counts.1))
        );
        let full = SemanticPruner::prune_with_tokens(html, "", &counter).unwrap();
        assert_eq!(full.markdown, "| A | B |\n\n| 1 | 2 |");
        assert_eq!(full.tables.len(), 1);
    }

    #[test]
    fn markdown_preserves_source_tree_depth_and_byte_limits() {
        // The HTML5 tree builder ignores duplicate html tags. Count them in source.
        assert!(parse(&"<html>".repeat(MAX_HTML_NODES - 1)).is_ok());
        for html in [
            "<html>".repeat(MAX_HTML_NODES),
            "<br>".repeat(MAX_HTML_NODES - 3),
            "<div>".repeat(130),
        ] {
            assert_eq!(parse(&html).unwrap_err(), "HTML_LIMIT_EXCEEDED");
        }
        assert_eq!(
            parse(&"x".repeat(crate::security::MAX_BYTES + 1)).unwrap_err(),
            "HTML_TOO_LARGE"
        );
        // Literal angle brackets in raw text can overshoot the bound without
        // actually exceeding the limit. Only the exact count may reject them.
        assert_eq!(
            markdown(&format!(
                "<script>{}</script><p>Visible</p>",
                "<".repeat(MAX_HTML_NODES)
            )),
            "Visible"
        );
    }
}
