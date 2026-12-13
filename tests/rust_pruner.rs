use super::*;

#[test]
fn live_snapshots_omit_static_hints() {
    let result = SemanticPruner::prune_live("<iframe srcdoc></iframe>", "", false).unwrap();
    let json = serde_json::to_value(result).unwrap();
    assert!(json.get("static_incomplete_reasons").is_none());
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
        result.actions[0].href.as_deref(),
        Some("https://example.com/page")
    );
    assert_eq!(
        result.actions[1].href.as_deref(),
        Some("https://example.com/next")
    );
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
