//! Experimental Linux-only renderer. The worker gets no socket, URL, headers,
//! environment credentials, file loader or browser handles. The parent owns HTTP.
use super::{security, FetchStageDurations, PrunedResult, SocketAddr, TurboEngine};
use crate::pruner::mount::{self, Job, MAX_WRITE};
use serde::{Deserialize, Serialize};
use std::{process::Stdio, time::Duration};
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::process::Command;
use url::Url;

mod worker;
pub use worker::run_worker;

#[cfg(test)]
#[path = "../../../tests/rust_native_js.rs"]
mod tests;

const WORKER: &str = "/aerobrowse-js-worker";
const MAX_FETCH: usize = 64 * 1024;
// One JSON string, including the worst case of a six-byte escape per byte.
const FRAME: usize = 6 * MAX_WRITE + 1024;
const WALL: Duration = Duration::from_millis(500);

#[derive(Serialize, Deserialize)]
enum Event {
    Fetch(String),
    Html(String),
    Text(String),
}

fn media_type(response: &reqwest::Response) -> Option<&str> {
    let mut values = response.headers().get_all("content-type").iter();
    let mut parts = values.next()?.to_str().ok()?.split(';');
    let mime = parts.next()?.trim();
    (values.next().is_none() && parts.all(|p| p.trim().eq_ignore_ascii_case("charset=utf-8")))
        .then_some(mime)
}

pub(super) fn eligible_response(response: &reqwest::Response) -> bool {
    media_type(response).is_some_and(|s| s.eq_ignore_ascii_case("text/html"))
        && !response.headers().contains_key("content-security-policy")
        && !response.headers().contains_key("content-disposition")
}

struct Page<'a> {
    engine: &'a TurboEngine,
    url: &'a Url,
    addresses: &'a [SocketAddr],
}

impl Page<'_> {
    async fn get(&self, path: &str) -> Option<String> {
        if path.is_empty()
            || path.len() > 8192
            || path
                .chars()
                .any(|c| c == '\\' || c.is_whitespace() || c.is_control())
        {
            return None;
        }
        let joined = self.url.join(path).ok()?;
        let url = security::parse_url_with_allowlist(joined.as_str(), &self.engine.allowed).ok()?;
        if url.origin() != self.url.origin() {
            return None;
        }
        // Reuse the final page's validated IPs and port. Never forward caller
        // headers, follow a redirect, or let the JS runtime resolve a hostname.
        let mut response = self
            .engine
            .request_with_pinned_addresses(
                &url,
                self.addresses,
                &mut FetchStageDurations::default(),
                false,
                None,
            )
            .await
            .ok()?;
        let mime = media_type(&response)?;
        if response.status() != 200
            || !(mime.eq_ignore_ascii_case("application/json")
                || mime.eq_ignore_ascii_case("text/plain"))
            || response
                .headers()
                .get_all("content-encoding")
                .iter()
                .any(|v| !super::identity_encoding(v))
            || response
                .content_length()
                .is_some_and(|n| n > MAX_FETCH as u64)
        {
            return None;
        }
        let mut bytes = Vec::new();
        while let Some(chunk) = response.chunk().await.ok()? {
            if bytes.len() + chunk.len() > MAX_FETCH {
                return None;
            }
            bytes.extend_from_slice(&chunk);
        }
        String::from_utf8(bytes).ok()
    }

    async fn execute(&self, job: &Job) -> Option<Event> {
        let mut command = Command::new("/usr/bin/prlimit");
        command.env_clear().args([
            "--as=134217728",
            "--cpu=1",
            "--core=0",
            "--",
            "/usr/bin/bwrap",
            "--unshare-all",
            "--unshare-user",
            "--disable-userns",
            "--die-with-parent",
            "--new-session",
            "--cap-drop",
            "ALL",
            "--clearenv",
            "--setenv",
            "TOKIO_WORKER_THREADS",
            "1",
            "--setenv",
            "MALLOC_ARENA_MAX",
            "1",
        ]);
        for dir in ["/lib", "/lib64", "/usr/lib", "/usr/lib64"] {
            if std::path::Path::new(dir).exists() {
                command.args(["--ro-bind", dir, dir]);
            }
        }
        let mut child = command
            .arg("--ro-bind")
            .arg(std::env::current_exe().ok()?)
            .args([WORKER, "--remount-ro", "/", "--", WORKER, "js-worker"])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .kill_on_drop(true)
            .spawn()
            .ok()?;
        let result = tokio::time::timeout(WALL, async {
            let mut input = child.stdin.take()?;
            // At most one path request plus one final write, both bounded.
            let mut output =
                BufReader::new(child.stdout.take()?.take((FRAME + 6 * 8192 + 32) as u64));
            let mut frame = serde_json::to_vec(job).ok()?;
            let mut fetched = false;
            loop {
                frame.push(b'\n');
                input.write_all(&frame).await.ok()?;
                frame.clear();
                output.read_until(b'\n', &mut frame).await.ok()?;
                if frame.last() != Some(&b'\n') {
                    return None;
                }
                match serde_json::from_slice(&frame).ok()? {
                    Event::Fetch(path) if !fetched => {
                        fetched = true;
                        frame = serde_json::to_vec(&self.get(&path).await?).ok()?;
                    }
                    Event::Fetch(_) => return None,
                    write => {
                        drop(input);
                        return child.wait().await.ok()?.success().then_some(write);
                    }
                }
            }
        })
        .await;
        if child.id().is_some() {
            let _ = child.kill().await;
        }
        result.ok().flatten()
    }
}

pub(super) async fn render(
    engine: &TurboEngine,
    url: &Url,
    addresses: &[SocketAddr],
    html: &str,
    mut original: PrunedResult,
) -> PrunedResult {
    let Some(job) = mount::plan(html, &original) else {
        return original;
    };
    let page = Page {
        engine,
        url,
        addresses,
    };
    let result = page.execute(&job).await.and_then(|write| {
        let (is_html, value) = match write {
            Event::Html(s) => (true, s),
            Event::Text(s) => (false, s),
            Event::Fetch(_) => return None,
        };
        mount::apply(html, url.as_str(), &engine.tokens, is_html, &value)
    });
    if let Some(rendered) = result.filter(|p| p.markdown != original.markdown) {
        return rendered;
    }
    // A timeout, unsupported operation, empty write or policy denial must not
    // turn an incomplete page into a successful synthetic snapshot.
    if !original.needs_fidelity {
        original.needs_fidelity = true;
        original.static_incomplete_reasons = Some(vec!["javascript_shell".into()]);
    }
    original
}
