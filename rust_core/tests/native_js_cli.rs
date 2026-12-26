//! Opt-in end-to-end smoke test for hosts with working unprivileged user namespaces.
#![cfg(all(feature = "native-js", target_os = "linux"))]

use serde_json::{json, Value};
use std::{process::Stdio, time::Duration};
use tokio::{
    io::{AsyncBufReadExt, AsyncWriteExt, BufReader},
    net::TcpListener,
    process::Command,
};

#[tokio::test]
#[ignore = "requires Linux bubblewrap, prlimit and unprivileged user namespaces"]
async fn cli_requires_opt_in_and_keeps_fallback_and_session_after_a_timeout() {
    tokio::time::timeout(Duration::from_secs(15), async {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let base = format!("http://{}", listener.local_addr().unwrap());
        let server = tokio::spawn(async move {
            loop {
                let (stream, _) = listener.accept().await.unwrap();
                let mut reader = BufReader::new(stream);
                let mut request = String::new();
                while !request.ends_with("\r\n\r\n") {
                    assert!(reader.read_line(&mut request).await.unwrap() > 0);
                }
                let (mime, body) = match request.split_whitespace().nth(1).unwrap() {
                    "/order" => ("text/html", "<main id=app></main><script>fetch('/data').then(r=>r.text()).then(t=>setTimeout(()=>document.querySelector('#app').textContent=t,20))</script>"),
                    "/timeout" => ("text/html", "<div id=root></div><script>document.getElementById('root').textContent='partial';while(true){}</script>"),
                    "/data" => {
                        assert!(!request.contains("fixture-header"));
                        ("text/plain", "Delivery 721")
                    }
                    other => panic!("unexpected path {other}"),
                };
                let reply = format!("HTTP/1.1 200 OK\r\nContent-Type: {mime}\r\nConnection: close\r\n\r\n{body}");
                reader.get_mut().write_all(reply.as_bytes()).await.unwrap();
            }
        });
        for flag in [None, Some("true"), Some("1")] {
            let mut command = Command::new(env!("CARGO_BIN_EXE_aerobrowse"));
            command.env_clear().arg("turbo-session").env("AEROBROWSE_ALLOW_NETWORKS", "127.0.0.1/32");
            if let Some(value) = flag {
                command.env("AEROBROWSE_EXPERIMENTAL_NATIVE_JS", value);
            }
            let mut child = command.stdin(Stdio::piped()).stdout(Stdio::piped()).kill_on_drop(true).spawn().unwrap();
            let mut input = child.stdin.take().unwrap();
            let mut replies = BufReader::new(child.stdout.take().unwrap()).lines();
            for path in ["/order", "/timeout", "/order"] {
                let request = json!({"url":format!("{base}{path}"),"headers":{"User-Agent":"fixture-header"}});
                input.write_all(format!("{request}\n").as_bytes()).await.unwrap();
                let reply: Value = serde_json::from_str(&replies.next_line().await.unwrap().unwrap()).unwrap();
                assert_eq!(reply["success"], true);
                let rendered = flag == Some("1") && path == "/order";
                let result = &reply["result"];
                assert_eq!(result["needs_fidelity"], !rendered);
                assert_eq!(result["pruned"]["needs_fidelity"], !rendered);
                assert_eq!(result["pruned"]["markdown"], if rendered { "Delivery 721" } else { "" });
            }
            drop(input);
            assert!(child.wait().await.unwrap().success());
        }
        server.abort();
        assert!(server.await.unwrap_err().is_cancelled());
    }).await.expect("bounded CLI run");
}
