//! Controlled fixture scripts only. The CLI uses a disposable Linux sandbox.
use super::*;
use crate::{pruner::SemanticPruner, tokenizer::TokenCounter};
use tokio::net::TcpListener;

const PAGE: &str = "https://example.org/orders";
const DIRECT: &str = "document.querySelector('#app').innerHTML='<h2>Delivery 721</h2><button>Track order</button><span hidden>SECRET</span>'";

fn job(source: &str) -> Job {
    Job {
        id: "app".into(),
        source: source.into(),
        module: false,
    }
}

fn offline(source: &str) -> Option<Event> {
    worker::evaluate(&job(source), |_| panic!("unexpected fetch"))
}

fn plan(html: &str) -> Option<Job> {
    let baseline = SemanticPruner::prune_with_tokens(html, PAGE, &TokenCounter::indexed()).unwrap();
    mount::plan(html, &baseline)
}

#[test]
fn partial_html_preserves_static_content_metrics_and_non_executable_actions() {
    let html = format!(
        "<p>{}</p><main id=app><!--slot--></main><script>{DIRECT}</script>",
        "Terms apply. ".repeat(25)
    );
    let tokens = TokenCounter::indexed();
    let base = SemanticPruner::prune_with_tokens(&html, PAGE, &tokens).unwrap();
    assert!(base.needs_fidelity);
    let job = mount::plan(&html, &base).unwrap();
    let Some(Event::Html(write)) = offline(&job.source) else {
        panic!("missing HTML")
    };
    let result = mount::apply(&html, PAGE, &tokens, true, &write).unwrap();
    assert_eq!(result.original_chars, base.original_chars);
    assert_eq!(result.original_tokens, base.original_tokens);
    assert_eq!(
        result.extracted_tokens,
        Some(tokens.counts(&html, &result.markdown).unwrap().1)
    );
    assert!(result.markdown.contains("Terms apply."));
    assert!(result.markdown.contains("Delivery 721"));
    assert!(!result.markdown.contains("SECRET"));
    assert_eq!(result.actions.len(), 1);
    assert_eq!(result.actions[0].label, "Track order");
    assert!(!result.actions[0].executable);
    assert!(!result.quality.visibility_verified && !result.needs_fidelity);
    assert!(result.static_incomplete_reasons.unwrap().is_empty());
    assert_eq!(result.limitations, ["experimental_native_js"]);
}

#[test]
fn inline_modules_and_literal_text_do_not_create_markup() {
    let html = "<script type=module>document.getElementById('root').textContent='<button>📦 東京</button>'</script><div id=root></div>";
    let p = plan(html).unwrap();
    assert!(p.module);
    let Some(Event::Text(text)) = worker::evaluate(&p, |_| None) else {
        panic!("missing text")
    };
    let output = mount::apply(html, PAGE, &TokenCounter::indexed(), false, &text).unwrap();
    assert!(output.actions.is_empty());
    assert_eq!(output.markdown, "<button>📦 東京</button>");
}

#[test]
fn timers_use_virtual_order_clear_timeout_and_drain_microtasks() {
    let source = r#"
        const app = document.getElementById('app');
        const cancel = setTimeout(() => app.textContent='wrong', 900);
        clearTimeout(cancel);
        setTimeout((s) => Promise.resolve().then(() => app.textContent=s), 750, 'arrived');
        setTimeout(() => app.textContent='waiting', 10);
    "#;
    assert!(matches!(offline(source), Some(Event::Text(s)) if s == "arrived"));
    let long = "a word ".repeat(26);
    let html = format!("<p>{long}</p><div id=__next></div><script>setTimeout(()=>document.querySelector('#__next').textContent='ready', 10)</script>");
    assert_eq!(plan(&html).unwrap().id, "__next");
}

#[test]
fn mock_get_handles_promises_and_rejects_missing_or_invalid_data() {
    let request = job("fetch('/inventory.json').then(r=>r.json()).then(x=>{document.querySelector('#app').textContent=x.quantity+' units'})");
    let mut calls = Vec::new();
    let result = worker::evaluate(&request, |path| {
        calls.push(path);
        Some(r#"{"quantity":37}"#.into())
    });
    assert_eq!(calls, ["/inventory.json"]);
    assert!(matches!(result, Some(Event::Text(s)) if s == "37 units"));
    for data in [
        None,
        Some("bad JSON".into()),
        Some("x".repeat(MAX_FETCH + 1)),
    ] {
        assert!(worker::evaluate(&request, |_| data.clone()).is_none());
    }
    assert!(offline("fetch('/a', {method:'POST'})").is_none());
    assert!(offline("fetch('/a'); fetch('/b')").is_none());
}

#[test]
fn failed_or_pending_jobs_discard_earlier_writes() {
    for tail in [
        "throw Error('fixture')",
        "new Promise(()=>{})",
        "Promise.reject('no')",
        "setTimeout(()=>{throw Error('fixture')},0)",
        "setTimeout(()=>{},1001)",
        "for(let n=0;n<17;n++)setTimeout(()=>{},0)",
        "document.createElement('p')",
        "document.querySelector('#other')?.click()",
        "import('unsupported')",
    ] {
        assert!(offline(&format!("{DIRECT}; {tail}")).is_none(), "{tail}");
    }
}

#[test]
fn execution_is_bounded_and_has_no_cross_request_or_host_state() {
    assert!(offline(&format!("globalThis.sentinel = 42; {DIRECT}")).is_some());
    let check = "document.getElementById('app').textContent=[typeof sentinel,typeof process,typeof require,typeof std,typeof os,typeof WebSocket].join(',')";
    assert!(matches!(offline(check), Some(Event::Text(s)) if s == ["undefined"; 6].join(",")));
    for source in [
        "while(true){}",
        "const a='x'.repeat(16*1024*1024)",
        "document.querySelector('#app').textContent='x'.repeat(65537)",
        "function recur(){recur()} recur()",
    ] {
        assert!(
            offline(&format!("{DIRECT}; {source}")).is_none(),
            "{source}"
        );
    }
    assert!(offline(&format!("{DIRECT}{}", " ".repeat(mount::MAX_SCRIPT))).is_none());
    assert!(offline(DIRECT).is_some());
}

#[test]
fn only_one_empty_visible_mount_and_executable_inline_script_qualify() {
    assert!(plan("<div id=app></div><script>fetch('/analytics')</script>").is_none());
    assert!(plan("<div id=app></div><script>fetch('/a').then(()=>document.querySelector('#app').textContent==='test')</script>").is_none());
    assert!(plan("<div id=app></div><script>setTimeout(()=>document.querySelector('#other').innerHTML='test',10)</script>").is_none());
    for body in [
        "<div hidden id=app></div>",
        "<div id=app>SSR</div>",
        "<div id=app><button></button></div>",
        "<aside inert><div id=app></div></aside>",
        "<div id=app></div><div id=root></div>",
        "<div id=app></div><div id=app></div>",
        "<section style='display:none'><main id=app></main></section>",
        "<div id=app></div><base href='/elsewhere/'>",
        "<div id=app></div><script src='/a.js'></script>",
        "<div id=app></div><meta http-equiv='Content-Security-Policy' content=none>",
        "<div id=app></div><script>launch()</script>",
        "<div id=app></div><iframe src='/a'></iframe>",
    ] {
        assert!(
            plan(&format!("{body}<script>{DIRECT}</script>")).is_none(),
            "{body}"
        );
    }
    for attrs in [
        "type=application/json",
        "src=/app.js",
        "nomodule",
        "type=importmap",
    ] {
        assert!(plan(&format!(
            "<div id=app></div><script {attrs}>{DIRECT}</script>"
        ))
        .is_none());
    }
    assert!(plan(&format!("<script>{DIRECT}</script><main id=app></main>")).is_none());
    assert!(plan(&format!(
        "<main id=app></main><template><script>{DIRECT}</script></template>"
    ))
    .is_none());
}

#[test]
fn unsupported_or_oversized_fragments_do_not_clear_fidelity() {
    let html = "<main id=app></main>";
    let tokens = TokenCounter::indexed();
    for write in [
        " ",
        "<iframe src='/other'></iframe>",
        "<custom-element>Data</custom-element>",
        "<p>Please enable JavaScript</p>",
        &"<p>x</p>".repeat(2200),
        &"<div>".repeat(130),
    ] {
        assert!(mount::apply(html, PAGE, &tokens, true, write).is_none());
    }
}

#[tokio::test]
async fn worker_get_uses_the_page_origin_and_pinned_addresses_only() {
    let url = Url::parse("https://fixture.invalid:8123/path/page").unwrap();
    let engine = TurboEngine::default();
    let page = Page {
        engine: &engine,
        url: &url,
        addresses: &[],
    };
    for path in [
        "file:///tmp/x",
        "http://127.0.0.1/",
        "https://10.0.0.1/",
        "https://169.254.169.254/",
        "https://fixture.invalid/",
        "http://fixture.invalid:8123/",
        "//elsewhere.example/data",
        "https://name:secret@fixture.invalid:8123/",
        "\n.invalid",
        "\\other\\endpoint",
    ] {
        assert!(page.get(path).await.is_none(), "{path}");
    }
    assert_eq!(engine.clients.len(), 0);
    assert!(!TurboEngine::for_python(vec![]).native_js);
}

#[tokio::test]
async fn parent_broker_bounds_responses_and_never_follows_redirects() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let url = Url::parse("http://fixture.invalid/path/page").unwrap();
    let engine = TurboEngine::default();
    let page = Page {
        engine: &engine,
        url: &url,
        addresses: &[address],
    };
    let cases = [
        ("200 OK", "Content-Type: application/json", "{}", Some("{}")),
        (
            "200 OK",
            "Content-Type: text/plain; charset=UTF-8",
            "OK",
            Some("OK"),
        ),
        ("302 Found", "Location: /other", "", None),
        ("404 Not Found", "Content-Type: text/plain", "bad", None),
        ("200 OK", "Content-Type: text/html", "<p>bad</p>", None),
        (
            "200 OK",
            "Content-Type: text/plain\r\nContent-Encoding: gzip",
            "bad",
            None,
        ),
        (
            "200 OK",
            "Content-Type: text/plain",
            &"x".repeat(MAX_FETCH + 1),
            None,
        ),
    ];
    for (status, headers, body, expected) in cases {
        let serve = async {
            let (mut stream, _) = listener.accept().await.unwrap();
            let mut request = BufReader::new(&mut stream);
            let mut lines = String::new();
            while !lines.ends_with("\r\n\r\n") {
                assert!(request.read_line(&mut lines).await.unwrap() > 0);
            }
            assert!(lines.starts_with("GET /path/data HTTP/1.1\r\n"));
            let request = lines.to_ascii_lowercase();
            assert!(!request.contains("authorization:") && !request.contains("cookie:"));
            let response =
                format!("HTTP/1.1 {status}\r\n{headers}\r\nConnection: close\r\n\r\n{body}");
            let _ = stream.write_all(response.as_bytes()).await;
        };
        let (got, _) = tokio::join!(page.get("data"), serve);
        assert_eq!(got.as_deref(), expected);
    }
}
