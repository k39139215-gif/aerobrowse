//! End-to-end Markdown checks use only owned loopback listeners.
use std::{process::Output, time::Duration};
use tokio::{
    io::{AsyncBufReadExt, AsyncWriteExt, BufReader},
    net::{TcpListener, TcpStream},
    process::Command,
    time::timeout,
};

fn cli() -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_aerobrowse"));
    command
        .arg("markdown")
        .env_remove("AEROBROWSE_STAGE_TIMING")
        .env("AEROBROWSE_ALLOW_NETWORKS", "127.0.0.1/32")
        .kill_on_drop(true);
    command
}

async fn request(socket: &mut BufReader<TcpStream>) -> String {
    let mut line = String::new();
    while !line.ends_with("\r\n\r\n") {
        assert!(socket.read_line(&mut line).await.unwrap() > 0);
    }
    line.split_whitespace().nth(1).unwrap().to_owned()
}

async fn reply(socket: &mut BufReader<TcpStream>, body: &str) {
    let response = format!(
        "HTTP/1.1 200 OK\r\nContent-Length: {}\r\n\r\n{body}",
        body.len()
    );
    socket
        .get_mut()
        .write_all(response.as_bytes())
        .await
        .unwrap();
}

async fn run(command: &mut Command) -> Output {
    timeout(Duration::from_secs(10), command.output())
        .await
        .unwrap()
        .unwrap()
}

#[tokio::test]
async fn four_in_flight_in_input_order_and_a_fifth_reuses_a_connection() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let base = format!("http://{}", listener.local_addr().unwrap());
    let mut command = cli();
    for i in 1..=5 {
        command.arg(format!("{base}/{i}"));
    }
    let serve = async {
        let mut sockets = Vec::new();
        // No replies until the first four requests have reached the server.
        for _ in 0..4 {
            let mut socket = BufReader::new(listener.accept().await.unwrap().0);
            let path = request(&mut socket).await;
            sockets.push((path, socket));
        }
        sockets.sort_by(|a, b| a.0.cmp(&b.0));
        for (i, (path, _)) in sockets.iter().enumerate() {
            assert_eq!(path, &format!("/{}", i + 1));
        }
        assert!(timeout(Duration::from_millis(100), listener.accept())
            .await
            .is_err());
        // Only the first connection stays open. The fifth request must reuse it.
        while sockets.len() > 1 {
            let (path, mut socket) = sockets.pop().unwrap();
            let response =
                format!("HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 2\r\n\r\n{path}");
            socket
                .get_mut()
                .write_all(response.as_bytes())
                .await
                .unwrap();
        }
        let (path, mut socket) = sockets.pop().unwrap();
        reply(&mut socket, &path).await;
        assert_eq!(request(&mut socket).await, "/5");
        reply(&mut socket, "/5").await;
    };
    let (out, ()) = timeout(Duration::from_secs(12), async {
        tokio::join!(run(&mut command), serve)
    })
    .await
    .expect("bounded batch and connection reuse");
    assert!(out.status.success());
    assert!(out.stderr.is_empty());
    assert_eq!(
        out.stdout,
        b"/1\n\n---\n\n/2\n\n---\n\n/3\n\n---\n\n/4\n\n---\n\n/5"
    );
}

#[tokio::test]
async fn mixed_batch_keeps_successes_and_reports_only_indexed_errors() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let base = format!("http://{}", listener.local_addr().unwrap());
    let server = tokio::spawn(async move {
        for _ in 0..4 {
            let mut socket = BufReader::new(listener.accept().await.unwrap().0);
            match request(&mut socket).await.as_str() {
                "/a" => reply(&mut socket, "<p>Start</p>").await,
                "/b" => reply(&mut socket, "<p>End</p>").await,
                "/js" => reply(&mut socket, "<main id=app></main>").await,
                "/redirect" => {
                    let redirect = b"HTTP/1.1 302 Found\r\n\
                        Location: http://127.0.0.2/private?secret\r\n\
                        Content-Length: 0\r\n\r\n";
                    socket.get_mut().write_all(redirect).await.unwrap();
                }
                _ => panic!("unexpected route"),
            }
        }
    });
    let mut command = cli();
    command
        .arg(format!("{base}/a"))
        .arg("http://127.0.0.2/private?secret")
        .arg(format!("{base}/js"))
        .arg(format!("{base}/redirect"))
        .arg(format!("{base}/b"))
        .arg("--tokens");
    let out = run(&mut command).await;
    assert_eq!(out.status.code(), Some(1));
    assert_eq!(out.stdout, b"Start\n\n---\n\nEnd");
    let err = String::from_utf8(out.stderr).unwrap();
    let lines: Vec<_> = err.lines().collect();
    assert_eq!(lines.len(), 5);
    assert!(lines[0].starts_with("[1] cl100k_base original_tokens="));
    assert_eq!(lines[1], "[2] BLOCKED_DESTINATION");
    assert!(lines[2].starts_with("[3] FIDELITY_REQUIRED"));
    assert_eq!(lines[3], "[4] BLOCKED_DESTINATION");
    assert!(lines[4].starts_with("[5] cl100k_base original_tokens="));
    assert!(!err.contains("secret") && !err.contains("127.0.0."));
    server.await.unwrap();
}

#[tokio::test]
async fn inline_records_require_fidelity_instead_of_printing_only_navigation() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/", listener.local_addr().unwrap());
    let server = tokio::spawn(async move {
        let mut socket = BufReader::new(listener.accept().await.unwrap().0);
        request(&mut socket).await;
        reply(
            &mut socket,
            r#"<h1>Directory</h1><script>
            var data = [{"text":"First","tags":["one"]},{"text":"Second","tags":[]}];
            for (var i in data) {
                var d = data[i];
                var tags = d.tags.map(function(t) { return '<a>' + t + '</a>'; });
                document.write("<div>" + d['text'] + "</div>" + tags);
            }
        </script><nav>Next page</nav>"#,
        )
        .await;
    });
    let out = run(cli().arg(url)).await;
    server.await.unwrap();
    assert_eq!(out.status.code(), Some(1));
    assert!(out.stdout.is_empty());
    assert!(out.stderr.starts_with(b"FIDELITY_REQUIRED:"));
}

#[tokio::test]
async fn single_url_tokens_do_not_change_markdown_or_add_a_batch_prefix() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/", listener.local_addr().unwrap());
    let server = tokio::spawn(async move {
        for _ in 0..2 {
            let mut socket = BufReader::new(listener.accept().await.unwrap().0);
            assert_eq!(request(&mut socket).await, "/");
            reply(
                &mut socket,
                "<table><tr><th>Item<th>Cost<tr><td>Pen<td>3</table>",
            )
            .await;
        }
    });
    let plain = run(cli().arg(&url)).await;
    let tokens = run(cli().arg("--tokens").arg(&url)).await;
    assert!(plain.status.success() && tokens.status.success());
    assert_eq!(plain.stdout, b"| Item | Cost |\n| --- | --- |\n| Pen | 3 |");
    assert_eq!(tokens.stdout, plain.stdout);
    assert!(plain.stderr.is_empty());
    assert!(tokens.stderr.starts_with(b"cl100k_base original_tokens="));
    server.await.unwrap();
}

#[tokio::test]
async fn missing_url_and_invalid_network_config_fail_before_output() {
    let empty = run(&mut cli()).await;
    assert_eq!(empty.status.code(), Some(2));
    assert!(empty.stdout.is_empty());
    let invalid = run(cli()
        .env("AEROBROWSE_ALLOW_NETWORKS", "invalid")
        .args(["http://127.0.0.1/", "http://127.0.0.1/"]))
    .await;
    assert_eq!(invalid.status.code(), Some(1));
    assert!(invalid.stdout.is_empty());
    assert_eq!(
        String::from_utf8(invalid.stderr).unwrap().trim(),
        "INVALID_RUNTIME_CONFIG"
    );
}

#[tokio::test]
async fn screenshot_requires_isolation_and_one_output() {
    let url = "https://example.org";
    let output =
        run(cli()
            .env_remove("AEROBROWSE_CHROMIUM")
            .args([url, "--screenshot", "page.png"]))
        .await;
    assert_eq!(output.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&output.stderr).contains("NETWORK_ISOLATION_UNAVAILABLE"));
    for args in [
        vec![url, "--full-page"],
        vec![url, url, "--screenshot", "page.png"],
        vec![url, "--screenshot", "page.png", "--viewport", "0x700"],
        vec![url, "--screenshot", "page.jpg"],
    ] {
        assert_eq!(run(cli().args(args)).await.status.code(), Some(2));
    }
}

#[tokio::test]
async fn markdown_resolves_images_without_chromium_or_asset_requests() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/docs", listener.local_addr().unwrap());
    let mut command = cli();
    command.env_remove("AEROBROWSE_CHROMIUM").arg(&url);
    let serve = async {
        let mut socket = BufReader::new(listener.accept().await.unwrap().0);
        assert_eq!(request(&mut socket).await, "/docs");
        reply(
            &mut socket,
            "<base href='/assets/'><p>Guide</p><img alt='Diagram' src='fig.png'>",
        )
        .await;
    };
    let ((), output) = tokio::join!(serve, run(&mut command));
    assert!(output.status.success());
    assert!(String::from_utf8_lossy(&output.stdout).contains(&format!(
        "![Diagram](http://{}/assets/fig.png)",
        listener.local_addr().unwrap()
    )));
    assert!(timeout(Duration::from_millis(100), listener.accept())
        .await
        .is_err());
}
