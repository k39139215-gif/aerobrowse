use super::*;

#[test]
#[ignore = "explicit cold-process profiling experiment"]
fn profile_static_extraction_phases() {
    use std::time::Instant;
    let html = "<html><head><title>Profile</title></head><body><h1>Balance sheet</h1><table><tr><th scope=col>Account</th><th scope=col>Balance</th></tr><tr><td>Cash</td><td>42</td></tr></table><button>Update</button><span hidden>SECRET</span></body></html>";
    let begin = Instant::now();
    let document = Html::parse_document(html);
    let parse_ms = begin.elapsed().as_secs_f64() * 1000.0;
    let begin = Instant::now();
    SemanticPruner::validate_tree(&document).unwrap();
    let validate_ms = begin.elapsed().as_secs_f64() * 1000.0;
    let begin = Instant::now();
    SemanticPruner::static_signals(&document, true);
    let signals_ms = begin.elapsed().as_secs_f64() * 1000.0;
    let begin = Instant::now();
    let mut text = String::new();
    let nodes = SemanticPruner::candidates(&document);
    SemanticPruner::walk_tree_with_context(document.tree.root(), &mut text, false, "", 0);
    let walk_ms = begin.elapsed().as_secs_f64() * 1000.0;
    let begin = Instant::now();
    let _tables = tables::extract(&nodes);
    let tables_ms = begin.elapsed().as_secs_f64() * 1000.0;
    let begin = Instant::now();
    let encoding = tiktoken_rs::cl100k_base().unwrap();
    let tokenizer_ms = begin.elapsed().as_secs_f64() * 1000.0;
    let begin = Instant::now();
    let original = encoding.encode_ordinary(html).len();
    let extracted = encoding.encode_ordinary(&text).len();
    let encode_ms = begin.elapsed().as_secs_f64() * 1000.0;
    println!(
        "{}",
        serde_json::json!({"parse_ms":parse_ms,"validation_ms":validate_ms,"static_signals_ms":signals_ms,"walk_ms":walk_ms,"tables_ms":tables_ms,"tokenizer_ms":tokenizer_ms,"encoding_ms":encode_ms,"original_tokens":original,"raw_walk_tokens":extracted})
    );
}

#[test]
fn structured_tables_preserve_spans_headers_and_nested_ownership() {
    let html = r#"<table><caption>Balances</caption><thead>
      <tr><th rowspan=2>Account</th><th id=balance colspan=2 scope=colgroup>Balance</th></tr>
      <tr><th id=debit scope=col>Debit</th><th scope=col>Credit</th></tr></thead><tbody>
      <tr><th scope=row>Cash</th><td headers="balance debit">42</td><td>0</td></tr>
      <tr><th scope=row>Bank</th><td>7<table><tr><th>Nested</th><td>9</td></tr></table></td><td>1</td></tr>
    </tbody></table>"#;
    let value = serde_json::to_value(SemanticPruner::prune_live(html, "", false).unwrap()).unwrap();
    let tables = &value["tables"];
    assert_eq!(tables[0]["caption"], "Balances");
    assert_eq!(tables[0]["rows"][0][0]["rowspan"], "2");
    assert_eq!(tables[0]["rows"][0][1]["colspan"], "2");
    assert_eq!(
        tables[0]["rows"][1][0]["position"],
        serde_json::json!({"row":1,"column":1})
    );
    assert_eq!(
        tables[0]["rows"][2][1]["resolved_headers"],
        serde_json::json!([
            {"id":"balance","text":"Balance"},{"id":"debit","text":"Debit"}
        ])
    );
    assert_eq!(
        tables[0]["rows"][2][1]["inferred_headers"],
        serde_json::json!([])
    );
    assert_eq!(tables[0]["rows"][3][1]["text"], "7");
    assert_eq!(
        tables[0]["rows"][3][1]["nested_tables"],
        serde_json::json!([1])
    );
    assert_eq!(tables[1]["parent_table"], 0);
    assert_eq!(
        tables[1]["parent_cell"],
        serde_json::json!({"row":3,"column":1})
    );
    assert_eq!(tables[1]["rows"][0][1]["text"], "9");
    assert_eq!(
        tables[1]["rows"][0][1]["inferred_headers"],
        serde_json::json!([
            {"text":"Nested","row":0,"column":0,"scope":"auto"}
        ])
    );
}

#[test]
fn list_items_keep_citations_and_numbering_without_non_content_text() {
    let html = r#"<ol start="7"><li>First<span><style>.CSS_SECRET{display:none}</style>
        <a href="/ref">citation</a><script>JS_SECRET()</script></span>here</li>
        <li value="10"><noscript>FALLBACK_SECRET</noscript>Second</li>
        <li><span hidden>HIDDEN_SECRET</span><em>Third</em></li></ol>
        <ul><li><script>JS_SECRET()</script><style>CSS_SECRET</style></li>
        <li hidden>HIDDEN_SECRET</li><li>Visible <strong>entry</strong></li></ul>"#;
    for result in [
        SemanticPruner::prune_markdown(html, "", None).unwrap(),
        SemanticPruner::prune_live(html, "", false).unwrap(),
        SemanticPruner::prune(html, "").unwrap(),
    ] {
        assert!(!serde_json::to_string(&result).unwrap().contains("SECRET"));
        assert_eq!(
            result
                .markdown
                .lines()
                .filter(|s| !s.is_empty())
                .collect::<Vec<_>>(),
            [
                "7. First [citation]()here",
                "10. Second",
                "11. Third",
                "- Visible entry"
            ]
        );
    }
}

#[test]
fn list_items_in_pre_keep_literal_code_but_exclude_real_styles_and_scripts() {
    let html = "<pre>  example:\n  &lt;style&gt;<ul><li>note<style>CSS_SECRET</style>\
                <script>JS_SECRET</script><noscript>FALLBACK_SECRET</noscript></li></ul></pre>";
    for result in [
        SemanticPruner::prune_markdown(html, "", None).unwrap(),
        SemanticPruner::prune_live(html, "", false).unwrap(),
    ] {
        assert!(result.markdown.contains("  example:\n  <style>note"));
        assert!(!serde_json::to_string(&result).unwrap().contains("SECRET"));
    }
}

#[test]
fn list_items_filter_non_content_from_structured_text_fields() {
    let html = r#"<main aria-labelledby="notes"><table><tr><td><div lang="en">
        <ul id="notes"><li>Notes<span><style>CSS_SECRET</style>on</span>
        <script>JS_SECRET()</script><noscript>FALLBACK_SECRET</noscript>Rust</li></ul>
        </div></td></tr></table></main>"#;
    for result in [
        SemanticPruner::prune_live(html, "", false).unwrap(),
        SemanticPruner::prune(html, "").unwrap(),
    ] {
        let value = serde_json::to_value(result).unwrap();
        assert_eq!(value["landmarks"][0]["label"], "Notes on Rust");
        assert_eq!(value["language_regions"][0]["text"], "Notes on Rust");
        assert_eq!(value["tables"][0]["rows"][0][0]["text"], "Notes on Rust");
        assert!(!value.to_string().contains("SECRET"));
    }
}

#[test]
fn list_items_and_links_trim_only_same_page_content_shortcuts() {
    let html = r##"<a href="#bodyContent">Jump to content</a>
        <nav><ul><li><a href="#start-of-content">Skip to content</a></li>
        <li><a href="#examples">Examples</a></li></ul></nav>
        <a href="#main"><span>Skip to</span> main content</a>
        <p>Jump to content is a useful shortcut.</p>
        <a href="/guide">Skip to content</a>
        <a href="#section">Jump to content settings</a>"##;
    for result in [
        SemanticPruner::prune_markdown(html, "https://example.org/", None).unwrap(),
        SemanticPruner::prune_live(html, "https://example.org/", false).unwrap(),
    ] {
        let text = result.markdown;
        assert!(!text.contains("[Jump to content]"));
        assert!(!text.contains("Skip to main content"));
        assert!(!text.contains("- Skip to content"));
        assert!(text.contains("- [Examples](https://example.org/)"));
        assert!(text.contains("Jump to content is a useful shortcut."));
        assert!(text.contains("[Skip to content](https://example.org/guide)"));
        assert!(text.contains("[Jump to content settings](https://example.org/)"));
    }
}

#[test]
fn structured_tables_exclude_hidden_descendants_and_control_values() {
    let html = r#"<table hidden><tr><td>HIDDEN_TABLE_SECRET</td></tr></table>
      <table><tr><th scope=col>Public</th><td>42<span hidden>HIDDEN_CELL_SECRET</span>
      <textarea>FORM_VALUE_SECRET</textarea><template>TEMPLATE_SECRET</template></td></tr>
      <tr aria-hidden=true><td>HIDDEN_ROW_SECRET</td></tr></table>"#;
    let value = serde_json::to_value(SemanticPruner::prune_live(html, "", false).unwrap()).unwrap();
    assert_eq!(value["tables"][0]["rows"][0][1]["text"], "42");
    assert_eq!(value["tables"].as_array().unwrap().len(), 1);
    assert_eq!(value["tables"][0]["rows"].as_array().unwrap().len(), 1);
    assert!(!value.to_string().contains("SECRET"));
}

#[test]
fn table_header_inference_resets_row_spans_at_row_groups() {
    let html = r#"<table><thead><tr><th scope=col>A</th><th scope=col>B</th></tr></thead>
      <tbody><tr><th scope=rowgroup rowspan=900000>Group</th><td>42</td></tr></tbody>
      <tbody><tr><td>7</td><td>9</td></tr></tbody></table>"#;
    let value = serde_json::to_value(SemanticPruner::prune_live(html, "", false).unwrap()).unwrap();
    assert_eq!(
        value["tables"][0]["rows"][2][0]["position"],
        serde_json::json!({"row":2,"column":0})
    );
    assert_eq!(
        value["tables"][0]["rows"][2][0]["inferred_headers"],
        serde_json::json!([
            {"text":"A","row":0,"column":0,"scope":"col"}
        ])
    );
}

#[test]
fn live_snapshots_omit_static_hints() {
    let result = SemanticPruner::prune_live("<iframe srcdoc></iframe>", "", false).unwrap();
    let json = serde_json::to_value(result).unwrap();
    assert!(json.get("static_incomplete_reasons").is_none());
}

mod routing {
    use super::*;

    // Enough visible text to rule out the original short-shell heuristic.
    const INTRO: &str = "<p>Orders can be returned in their original condition. Please keep the invoice and the name of the person who accepted the delivery. Contact the fulfillment team to ask about completed shipments or to change the destination of a pending shipment.</p>";
    const EMPTY: &str = "<main id='app'></main>";
    const WRITE: &str = "document.querySelector('#app').innerHTML='<p>Order 721</p>'";

    fn check(label: &str, html: &str, expected: bool) {
        let page = SemanticPruner::extract(html, "", true, None).unwrap();
        assert_eq!(page.needs_fidelity, expected, "{label}");
        let plain = SemanticPruner::prune_markdown(html, "", None).unwrap();
        assert_eq!(plain.needs_fidelity, expected, "Markdown: {label}");
        let reasons = page.static_incomplete_reasons.unwrap();
        assert_eq!(
            reasons.iter().filter(|r| *r == "javascript_shell").count(),
            usize::from(expected),
            "{label}: {reasons:?}"
        );
    }

    #[test]
    fn inline_record_writes_need_fidelity_on_sparse_static_pages() {
        let script = r#"<script>
            var records = [{"tags":["one"],"text":"First"},{"text":"Second"}];
            for (var i in records) {
                var row = records[i];
                document.write("<div class='record'>" + row.text + "</div>");
            }
        </script>"#;
        let html = format!("<h1>Directory</h1>{script}<footer>Next page</footer>");
        check("inline records without a mount", &html, true);
        assert!(
            !SemanticPruner::prune_live(&html, "", false)
                .unwrap()
                .needs_fidelity
        );
        check(
            "substantial server content",
            &format!("{script}{INTRO}"),
            false,
        );
        check(
            "compact loop",
            r#"<script>const items=[{name:'A'}];for(let item of items){document.write(item.name)}</script>"#,
            true,
        );
        for (label, body) in [
            (
                "non-executable",
                script.replace("<script>", "<script type='application/json'>"),
            ),
            ("template", format!("<template>{script}</template>")),
            ("hidden", format!("<div hidden>{script}</div>")),
            (
                "external",
                script.replace("<script>", "<script src='/stats.js'>"),
            ),
            (
                "comment",
                script.replace("document.write", "// document.write"),
            ),
            (
                "block comment",
                script.replace("document.write", "/* document.write('X') */ console.log"),
            ),
            (
                "example string",
                script.replace(
                    "document.write",
                    "const sample = 'document.write(row.text)'; console.log",
                ),
            ),
            (
                "different binding",
                script.replace("in records", "in other"),
            ),
            (
                "deferred loop",
                script
                    .replace("for (", "function later() { for (")
                    .replace("</script>", "}</script>"),
            ),
            (
                "deferred write",
                script.replace("document.write", "const later = () => document.write"),
            ),
            (
                "unrelated object",
                script.replace("document.write", "preview.document.write"),
            ),
            (
                "write after loop",
                script.replace("document.write", "} if (ready) { document.write"),
            ),
            (
                "footer",
                "<script>document.write(new Date().getFullYear())</script>".into(),
            ),
        ] {
            check(label, &format!("<h1>Directory</h1>{body}"), false);
        }
    }

    #[test]
    fn partial_shell_flags_missing_orders_without_exposing_script_data() {
        let html = format!(
            "<title>Customer portal</title>{INTRO}{EMPTY}<p hidden>INTERNAL_LEDGER_NOTE</p>\
             <script>document.querySelector('#app').innerHTML='<h2>Delivery 721</h2><p>Depot 39</p><button>Track order</button>'</script>"
        );
        let page = SemanticPruner::prune(&html, "").unwrap();
        assert!(page.needs_fidelity);
        assert_eq!(
            page.static_incomplete_reasons.unwrap(),
            ["javascript_shell"]
        );
        assert!(page.markdown.contains("Orders can be returned"));
        for absent in [
            "Delivery 721",
            "Depot 39",
            "Track order",
            "INTERNAL_LEDGER_NOTE",
        ] {
            assert!(!page.markdown.contains(absent));
        }
        assert!(page.actions.is_empty());
        let live = SemanticPruner::prune_live(&html, "", false).unwrap();
        assert!(!live.needs_fidelity);
        assert!(live.static_incomplete_reasons.is_none());
    }

    #[test]
    fn direct_writes_require_the_matching_empty_mount() {
        for (label, body) in [
            ("module-direct", r#"<div id="root"> <!-- slot --> </div><script type="module"> document.getElementById("root").textContent = "Delivery 10"</script>"#),
            ("next-direct", "<main id='__next'></main><script>document.querySelector('#__next').innerHTML='<p>Order 721</p>'</script>"),
            ("app-inline-js", "<main id='app'></main><script type='text/javascript'>document.querySelector('#app').innerHTML='<p>Order 721</p>'</script>"),
        ] {
            check(label, &format!("{INTRO}{body}"), true);
        }
        check("script before mount", &format!("{INTRO}<script type='MODULE'>document.getElementById('app').textContent='Loaded'</script>{EMPTY}"), true);
        check("whitespace", &format!("{INTRO}{EMPTY}<script type=' Application/JavaScript '>document . querySelector ( '#app' ) . textContent = 'Ready'</script>"), true);
    }

    #[test]
    fn static_content_and_unrelated_scripts_keep_the_static_route() {
        let script = format!("<script>{WRITE}</script>");
        for (label, body) in [
            ("populated-main", format!("<main id='app'><h2>Order 721</h2></main>{script}")),
            ("button-only", format!("<div id='app'><button aria-label='Add'></button></div>{script}")),
            ("populated-next", "<div id='__next'><article>Depot 39</article></div><script src='/hydrate.js'></script>".into()),
            ("empty-no-js", EMPTY.into()),
            ("analytics", format!("{EMPTY}<script>performance.mark('read')</script>")),
            ("third-party", format!("{EMPTY}<script src='/stats.js'></script>")),
            ("json", format!("{EMPTY}<script type='application/json'>{WRITE}</script>")),
            ("wrong-target", format!("{EMPTY}{}", script.replace("#app", "#root"))),
            ("read-only", format!("{EMPTY}<script>document.querySelector('#app').innerHTML===''</script>")),
            ("hidden", format!("<aside hidden>{EMPTY}</aside>{script}")),
            ("inert", format!("<aside inert>{EMPTY}</aside>{script}")),
            ("aria-hidden", format!("<div aria-hidden='true'>{EMPTY}</div>{script}")),
            ("template", format!("{EMPTY}<template>{script}</template>")),
            ("noscript", format!("<noscript>{EMPTY}</noscript>{script}")),
            ("string", format!("{EMPTY}<script>const example=\"{WRITE}\"</script>")),
            ("comment", format!("{EMPTY}<script>/* {WRITE} */</script>")),
            ("populated-hydration", format!("<main id='root'>{INTRO}</main><script>hydrateRoot(document.getElementById('root'),view)</script>")),
        ] {
            check(label, &format!("{INTRO}{body}"), false);
        }
    }

    #[test]
    fn only_literal_leading_assignments_in_executable_inline_scripts_count() {
        for script in [
            "<script src='app.js'>document.querySelector('#app').innerHTML='external'</script>",
            "<script nomodule>document.querySelector('#app').textContent='legacy'</script>",
            "<script language='vbscript'>document.querySelector('#app').textContent='data'</script>",
            "<script type='importmap'>document.querySelector('#app').innerHTML='data'</script>",
            "<script>document.getElementById('app').textContent == 'done'</script>",
            "<script>document.querySelector('#app').innerHTML += 'more'</script>",
            "<script>document.querySelector('#app').innerHTML = </script>",
            "<script>document.querySelector('#app button').textContent='done'</script>",
            "<script>document.getElementById('#app').textContent='wrong id'</script>",
            "<script>document.querySelector('#app').outerHTML='other'</script>",
            "<script>fetch('/data').then(r=>{document.querySelector('#app').innerHTML=r})</script>",
            "<script>const el=document.querySelector('#app'); el.textContent='done'</script>",
            "<script type='module' src='/dashboard.mjs'></script>",
        ] {
            check(script, &format!("{INTRO}{EMPTY}{script}"), false);
        }
        check("custom id", &format!("{INTRO}<main id='orders'></main><script>document.querySelector('#orders').innerHTML='new'</script>"), false);
        check(
            "populated first match",
            &format!("{INTRO}<main id='app'>Rendered</main>{EMPTY}<script>{WRITE}</script>"),
            false,
        );
        check("different populated target", &format!("{INTRO}{EMPTY}<div id='root'>Rendered</div><script>document.getElementById('root').textContent='new'</script>"), false);
    }

    #[test]
    fn explicit_inline_visibility_applies_to_the_target_and_its_ancestors() {
        for (mark, expected) in [
            ("<div id='app' style='display: none'></div>", false),
            (
                "<aside style='visibility: HIDDEN !important'><div id='app'></div></aside>",
                false,
            ),
            (
                "<div id='app' style='display: block; color: red'></div>",
                true,
            ),
        ] {
            check(
                mark,
                &format!("{INTRO}{mark}<script>{WRITE}</script>"),
                expected,
            );
        }
    }

    #[test]
    fn held_out_and_static_stress_pages_do_not_request_fidelity() {
        let held_out: Vec<serde_json::Value> =
            serde_json::from_str(include_str!("compatibility/held_out.json")).unwrap();
        for case in held_out {
            check(
                case["id"].as_str().unwrap(),
                case["html"].as_str().unwrap(),
                false,
            );
        }
        // Reduced static fixtures keep only the markup relevant to routing.
        let invoice =
            "<main>Invoice 921<button>Download PDF</button><span hidden>Internal</span></main>";
        for (label, body) in [
            ("invoice", invoice),
            ("start-redirect", invoice),
            ("multilingual", "<p>東京支店 배송 완료 📦✅</p><template>Hidden</template>"),
            ("malformed", "<p>Dock A<p>Late shipment <b>BK-019</b><ul><li>Crate 8<li>Crate 9"),
            ("expanded-links", "<main><a href='/p/000'>R000</a><a href='/p/001'>R001</a></main>"),
            ("large-ledger", "<main><p>Shipment 0000 清点完毕</p><button>Print manifest</button></main>"),
            ("nano-faq", "<h1>FAQ</h1><a href='#app'>App</a>"),
            ("gcc-news", "<article><h1>News</h1><pre>document.querySelector('#app').innerHTML='example'</pre></article>"),
            ("expat-reference", "<article><h2>Parser</h2><code>&lt;div id='app'&gt;</code></article>"),
            ("orders-1000", "<table><tr><th>Order</th></tr><tr><td>PO-1000</td></tr></table>"),
            ("json-catalog", "<h1>Public catalog</h1><script type='application/json'>[{\"sku\":\"P000750\"}]</script>"),
        ] {
            check(label, body, false);
        }
        for bytes in [8191, 8192, 8193] {
            let mut html = String::from("<main>Parcel 292</main><!--");
            html.push_str(&".".repeat(bytes - html.len() - 3));
            html.push_str("-->");
            check(&format!("html-{bytes}"), &html, false);
        }
    }

    #[test]
    fn short_dynamic_shells_and_rendered_framework_pages_keep_their_routes() {
        // Only the routing-relevant fragments are needed here. No JS runtime is involved.
        for (label, body) in [
            (
                "react",
                "<div id='app'></div><script src='/app.js'></script>",
            ),
            (
                "vue",
                "<div id='app' data-v-app></div><script src='/app.js'></script>",
            ),
            (
                "angular",
                "<app-root></app-root><script src='/app.js'></script>",
            ),
            (
                "async-stock",
                "<main id='app'></main><script>fetch('/inventory.json')</script>",
            ),
            (
                "module-stock",
                "<main id='app'></main><script type='module' src='/dashboard.mjs'></script>",
            ),
        ] {
            check(label, body, true);
        }
        check(
            "nextjs",
            &format!("<main id='__next'>{INTRO}</main><script src='/hydrate.js'></script>"),
            false,
        );
        for (label, fragment) in [
            ("same-frame", "<iframe src='/frame'></iframe>"),
            (
                "cross-frame",
                "<iframe src='https://other.example/foreign'></iframe>",
            ),
            (
                "shadow",
                "<template shadowrootmode='open'>Balance 73</template>",
            ),
            (
                "forms",
                "<form><input required><button>Send</button></form>",
            ),
            ("lazy", "<div id='late'></div>"),
            ("routing", "<a href='/details'>Open details</a>"),
            ("tables", "<table><tr><td>42</td></tr></table>"),
        ] {
            let payload = format!("<main>{fragment}{INTRO}</main>");
            check(label, &payload, false);
            let js = serde_json::to_string(&payload).unwrap();
            check(
                label,
                &format!("{EMPTY}<script>document.querySelector('#app').innerHTML={js}</script>"),
                true,
            );
        }
    }
}

#[test]
fn shared_pruner_vectors() {
    let cases: Vec<serde_json::Value> =
        serde_json::from_str(include_str!("vectors/pruner_cases.json")).unwrap();
    let mut failures = Vec::new();
    for case in cases {
        let html = case["html"].as_str().unwrap();
        let value = SemanticPruner::prune(html, case["base_url"].as_str().unwrap()).unwrap();
        let actions: Vec<_> = value
            .actions
            .iter()
            .map(|a| serde_json::json!({"label":a.label,"href":a.href}))
            .collect();
        if serde_json::json!(actions) != case["actions"] {
            failures.push(format!("{} actions: {:?}", case["name"], actions));
        }
        if value.needs_fidelity != case["needs_fidelity"].as_bool().unwrap() {
            failures.push(format!("{} needs_fidelity", case["name"]));
        }
        let output = serde_json::to_string(&value).unwrap();
        if serde_json::json!(value.static_incomplete_reasons) != case["static_incomplete_reasons"] {
            failures.push(format!("{} static_incomplete_reasons", case["name"]));
        }
        for secret in case["absent"].as_array().unwrap() {
            if output.contains(secret.as_str().unwrap()) {
                failures.push(format!("{} leaked {secret}", case["name"]));
            }
        }
        if let Some(expected) = case["markdown"].as_str() {
            if value.markdown != expected {
                failures.push(format!("{} markdown: {:?}", case["name"], value.markdown));
            }
        }
    }
    assert!(failures.is_empty(), "{}", failures.join("\n"));
}

#[test]
fn quality_node_count_tracks_explicit_source_markup() {
    // Expected counts are one plus the number of BeautifulSoup descendants
    // with the Python baseline's html.parser builder.
    let cases = [
        ("", 1),
        ("<p>hello</p>", 3),
        (" <p>a&amp;b</p> ", 5),
        ("<!-- <html><head> --><p>a</p>", 4),
        ("<head><title>X</title></head><p>A</p>", 6),
        ("<HTML><p>A</p></HTML>", 4),
        ("<table><tr><td>A</td></tr></table>", 5),
        ("<table><tbody><tr><td>A</td></tr></tbody></table>", 6),
        ("<template shadowrootmode='open'><slot></slot><p>Hi</p></template>", 5),
        (r#"<script>const x = "<html>";</script><title>x <b> &amp;</title>"#, 5),
        ("left</unknown>right", 3),
        ("<style/>plain", 3),
        (
            "<!doctype html><html><head><title>X</title></head><body><main><p>Hi</p></main><script>x</script></body></html>",
            12,
        ),
    ];
    for (html, expected) in cases {
        let result = SemanticPruner::prune_live(html, "", false).unwrap();
        assert_eq!(result.quality.node_count, expected, "{html}");
    }
}

#[test]
fn both_extraction_and_source_node_limits_are_enforced() {
    // Browsers discard repeated root tags, so only the source count sees them.
    let oversized_source = "<html>".repeat(100_000);
    assert_eq!(
        SemanticPruner::prune_live(&oversized_source, "", false).unwrap_err(),
        "HTML_LIMIT_EXCEEDED"
    );

    // The extraction tree adds html, head, and body to this source fragment.
    let oversized_tree = "<br>".repeat(99_997);
    assert_eq!(
        SemanticPruner::prune_live(&oversized_tree, "", false).unwrap_err(),
        "HTML_LIMIT_EXCEEDED"
    );
}

#[test]
fn measures_real_tokens_and_rejects_deep_documents() {
    let html = "<h1>Hello Ã¤Â¸â€“Ã§â€¢Å’</h1>";
    let result = SemanticPruner::prune(html, "").expect("fixture should parse");
    let enc = tiktoken_rs::cl100k_base().expect("tokenizer should initialize");
    assert_eq!(
        result.original_tokens,
        Some(enc.encode_ordinary(html).len())
    );
    assert_eq!(result.original_chars, html.chars().count());
    assert!(result.tokenizer.is_some());
    assert!(
        SemanticPruner::prune(&("<div>".repeat(200) + "x" + &"</div>".repeat(200)), "").is_err()
    );
}
#[test]
fn does_not_expose_form_values_as_actions() {
    let result = SemanticPruner::prune(
        "<textarea>SECRET</textarea><input type=hidden value=TOKEN><iframe title=Report></iframe>",
        "",
    )
    .expect("fixture parses");
    assert!(!result.markdown.contains("SECRET"));
    assert!(result.markdown.contains("Report"));
    assert!(result
        .actions
        .iter()
        .all(|a| !a.executable && !a.label.contains("SECRET")));
}
#[test]
fn hidden_ancestors_and_credential_urls_do_not_leak_into_actions() {
    let result = SemanticPruner::prune(
        r#"<div hidden><button>HIDDEN_SECRET</button></div><template><button>TEMPLATE_SECRET</button></template><a href="https://user:SECRET@example.com/page?token=SECRET"> </a><a href="/next?q=TOKEN">Next</a><input type=submit value=SECRET>"#,
        "https://example.com/base",
    ).expect("fixture parses");
    let output = serde_json::to_string(&result).expect("serialize");
    assert!(!output.contains("SECRET"));
    assert_eq!(result.actions.len(), 3);
    assert_eq!(
        result
            .actions
            .iter()
            .map(|action| action.id)
            .collect::<Vec<_>>(),
        vec![1, 2, 3]
    );
    assert_eq!(
        result.actions[0].href.as_deref(),
        Some("https://example.com/page")
    );
    assert_eq!(
        result.actions[1].href.as_deref(),
        Some("https://example.com/next")
    );
}

#[test]
fn declared_semantics_follow_controls_and_do_not_disclose_form_values() {
    let html = r#"<fieldset disabled><legend hidden>First</legend>
        <legend><button>Frozen</button></legend></fieldset>
        <span id="label-private">Schedule</span><span id="note-private">In UTC</span>
        <span id="data-private"><textarea>SECRET</textarea><i hidden>SECRET</i></span>
        <input aria-labelledby="label-private" aria-label="Backup" type=radio
            aria-describedby="note-private data-private" value="SECRET">
        <button aria-disabled="TRUE" aria-current="page" aria-haspopup="listbox">Go</button>
        <button aria-pressed="SECRET" aria-controls="label-private" form="note-private">Other</button>"#;
    let result = SemanticPruner::extract(html, "", true, None).unwrap();
    let actions = &result.actions;
    let [frozen, textarea, radio, go, other] = actions.as_slice() else {
        panic!("missing control")
    };
    assert_eq!(textarea.tag, "textarea");
    assert!(frozen.disabled && go.disabled);
    assert_eq!(radio.label, "Schedule");
    assert_eq!(radio.attributes["default_checked"], false);
    assert_eq!(radio.attributes["description"], "In UTC");
    assert_eq!(go.attributes["aria-current"], "page");
    assert_eq!(go.attributes["aria-haspopup"], "listbox");
    assert_eq!(other.attributes.len(), 1);
    assert_eq!(other.attributes["controls"], "Schedule");
    assert!(actions.iter().all(|a| !a.executable));
    let json = serde_json::to_string(actions).unwrap();
    assert!(!json.contains("SECRET") && !json.contains("-private"));
    let plain = SemanticPruner::extract("<button>Copy</button>", "", true, None).unwrap();
    assert!(!serde_json::to_value(&plain.actions[0])
        .unwrap()
        .as_object()
        .unwrap()
        .contains_key("attributes"));
}

#[test]
fn accessible_name_priority_and_image_text_match_static_contract() {
    let result = SemanticPruner::prune(
        r#"<label for="n">Full name</label><input id="n"><button aria-label="Accessible">Visual</button><a href="/photo"><img alt="Photo detail"></a>"#,
        "https://example.com",
    ).expect("fixture parses");
    assert_eq!(result.actions[0].label, "Full name");
    assert_eq!(result.actions[1].label, "Accessible");
    assert_eq!(result.actions[2].label, "Photo detail");
}
#[test]
fn hidden_descendant_text_does_not_escape_in_action_labels() {
    let result = SemanticPruner::prune("<button>Safe<span hidden>SECRET</span></button>", "")
        .expect("fixture parses");
    assert_eq!(result.actions[0].label, "Safe");
    assert!(!serde_json::to_string(&result)
        .expect("serialize")
        .contains("SECRET"));
}

#[test]
fn nested_list_actions_labels_and_tables_are_collected_in_document_order() {
    let html = r#"<ol reversed><li><a href='top'>Top</a><ul><li><button>Open</button></li><li><label for='q'>Quantity</label><input id='q' value='SECRET'></li></ul></li><li value='7'><a href='more'>More…</a></li><li><table><tr><td>Cell</td></tr></table></li></ol>"#;
    let page = SemanticPruner::extract(html, "https://example.org/docs/", true, None).unwrap();
    assert_eq!(
        page.actions
            .iter()
            .map(|a| a.label.as_str())
            .collect::<Vec<_>>(),
        ["Top", "Open", "Quantity", "More…"]
    );
    assert!(page.actions.iter().all(|a| !a.executable));
    assert_eq!(page.tables.len(), 1);
    assert!(!serde_json::to_string(&page).unwrap().contains("SECRET"));
    assert!(page.markdown.starts_with("3. [Top](https://example.org/docs/top)\n  - Open\n  - Quantity[input text ]\n7. [More…](https://example.org/docs/more)\n6. | Cell |"), "{}", page.markdown);
}

#[test]
fn preformatted_indentation_and_literal_fences_survive_normalization() {
    let source = "  if ready:\n\tprint(1)  \n\n\n    print(2)\n```\n  done";
    for (open, close) in [
        ("<pre>", "</pre>"),
        ("<code>", "</code>"),
        ("<pre><code>", "</code></pre>"),
    ] {
        let html = format!("{open}{source}<style>SECRET</style>{close}");
        let expected = format!("````\n{source}\n````");
        assert_eq!(
            SemanticPruner::prune_markdown(&html, "", None)
                .unwrap()
                .markdown,
            expected
        );
        assert_eq!(
            SemanticPruner::prune_live(&html, "", false)
                .unwrap()
                .markdown,
            expected
        );
    }
}

#[test]
fn abbreviated_link_labels_require_a_nonblank_title() {
    let html = "<a href='/a'>One...</a> <a href='/b' title=' '>Two…</a> <a href='/c' title='Three items'>Three...</a>";
    let page = SemanticPruner::extract(html, "https://example.org", true, None).unwrap();
    assert_eq!(page.markdown,"[One...](https://example.org/a) [Two…](https://example.org/b) [Three items](https://example.org/c)");
    assert_eq!(
        page.actions
            .iter()
            .map(|a| a.label.as_str())
            .collect::<Vec<_>>(),
        ["One...", "Two…", "Three items"]
    );
}
