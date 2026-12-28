//! Bounded, DNS-pinned HTTP. No environment proxy, cookies or automatic redirects.
use crate::pruner::{PrunedResult, SemanticPruner};
use crate::security::{self, DEADLINE, MAX_BYTES};
use crate::tokenizer::TokenCounter;
use ipnet::IpNet;
use reqwest::redirect::Policy;
use serde::Serialize;
use std::collections::HashMap;
use std::io::{self, Read, Write};
use std::net::SocketAddr;
use std::sync::Mutex;
use std::time::Instant;
use tokio::io::{AsyncBufRead, AsyncBufReadExt, AsyncWrite, AsyncWriteExt};

#[cfg(all(feature = "native-js", target_os = "linux"))]
pub(crate) mod native_js;

#[derive(Serialize)]
pub struct TurboResponse {
    pub pruned: PrunedResult,
    pub elapsed_ms: u128,
    pub needs_fidelity: bool,
    pub url: String,
    pub status_code: u16,
}

const MAX_CACHED_CLIENTS: usize = 16;
const MAX_SESSION_FRAME_BYTES: usize = 16 * 1024;
const PAGE_ENCODINGS: &str = "gzip, br";

#[derive(Default)]
struct PinnedClientPool {
    clients: Mutex<HashMap<(url::Origin, Vec<SocketAddr>), reqwest::Client>>,
}

impl PinnedClientPool {
    fn get_or_create<F>(
        &self,
        origin: url::Origin,
        addresses: &[SocketAddr],
        create: F,
    ) -> Result<reqwest::Client, String>
    where
        F: FnOnce() -> Result<reqwest::Client, String>,
    {
        let key = (origin, addresses.to_vec());
        let mut clients = self.clients.lock().map_err(|_| "TRANSPORT_ERROR")?;
        if let Some(client) = clients.get(&key) {
            return Ok(client.clone());
        }

        let client = create()?;
        if clients.len() < MAX_CACHED_CLIENTS {
            clients.insert(key, client.clone());
        }
        Ok(client)
    }

    #[cfg(test)]
    fn len(&self) -> usize {
        self.clients
            .lock()
            .map(|clients| clients.len())
            .unwrap_or(0)
    }
}

enum FetchMode<'a> {
    Structured(Option<&'a HashMap<String, String>>),
    Markdown { tokens: bool },
}

pub struct TurboEngine {
    clients: PinnedClientPool,
    allowed: Vec<IpNet>,
    tokens: TokenCounter,
    #[cfg(all(feature = "native-js", target_os = "linux"))]
    native_js: bool,
}

pub async fn run_stdio_session() -> io::Result<()> {
    let input = tokio::io::stdin();
    let output = tokio::io::stdout();
    run_session(tokio::io::BufReader::new(input), output).await
}

async fn run_session<R, W>(mut reader: R, mut writer: W) -> io::Result<()>
where
    R: AsyncBufRead + Unpin,
    W: AsyncWrite + Unpin,
{
    let engine = TurboEngine::from_env()?;
    let mut line = Vec::new();
    loop {
        line.clear();
        let Some(frame_is_valid) = read_bounded_line(&mut reader, &mut line).await? else {
            return Ok(());
        };
        let response = if !frame_is_valid {
            Err("REQUEST_TOO_LARGE".into())
        } else {
            match serde_json::from_slice::<serde_json::Value>(&line) {
                Ok(request) => match request.get("url").and_then(serde_json::Value::as_str) {
                    Some(url) => {
                        let headers = request
                            .get("headers")
                            .and_then(serde_json::Value::as_object)
                            .map(|values| {
                                values
                                    .iter()
                                    .filter_map(|(key, value)| {
                                        value.as_str().map(|value| (key.clone(), value.to_owned()))
                                    })
                                    .collect::<HashMap<_, _>>()
                            });
                        engine.fetch_with_headers(url, headers.as_ref()).await
                    }
                    None => Err("INVALID_REQUEST".into()),
                },
                Err(_) => Err("INVALID_REQUEST".into()),
            }
        };
        writer.write_all(&encode_session_line(response)?).await?;
        writer.flush().await?;
    }
}

fn encode_session_line(response: Result<TurboResponse, String>) -> serde_json::Result<Vec<u8>> {
    // Serialize large tables directly, without building and copying a JSON value tree.
    #[derive(Serialize)]
    struct Success {
        success: bool,
        result: TurboResponse,
    }

    let error = |code: &str| {
        serde_json::to_vec(&serde_json::json!({
            "success": false,
            "error": {"code": code, "message": "Operation failed"}
        }))
    };
    let mut line = match response {
        Ok(result) => serde_json::to_vec(&Success {
            success: true,
            result,
        })
        .or_else(|_| error("SERIALIZATION_ERROR")),
        Err(code) => error(&code),
    }?;
    line.push(b'\n');
    Ok(line)
}

async fn read_bounded_line<R>(reader: &mut R, line: &mut Vec<u8>) -> io::Result<Option<bool>>
where
    R: AsyncBufRead + Unpin,
{
    let mut oversized = false;
    let mut has_data = false;
    loop {
        let (chunk, count, terminated) = {
            let available = reader.fill_buf().await?;
            if available.is_empty() {
                return Ok(has_data.then_some(!oversized));
            }
            let newline = available.iter().position(|byte| *byte == b'\n');
            let count = newline.map_or(available.len(), |position| position + 1);
            (available[..count].to_vec(), count, newline.is_some())
        };
        has_data = true;
        if !oversized && line.len().saturating_add(chunk.len()) <= MAX_SESSION_FRAME_BYTES {
            line.extend_from_slice(&chunk);
        } else {
            oversized = true;
        }
        reader.consume(count);
        if terminated {
            return Ok(Some(!oversized));
        }
    }
}

#[derive(Default, Serialize)]
struct FetchStageDurations {
    url_validation: u64,
    tokenizer_prewarm_dispatch: u64,
    dns_resolution: u64,
    client_construction: u64,
    request_to_headers: u64,
    body_read: u64,
    static_parse_extract_and_tokenize: u64,
}

impl FetchStageDurations {
    fn add(slot: &mut u64, started: Option<Instant>) {
        if let Some(started) = started {
            *slot = slot.saturating_add(started.elapsed().as_micros().min(u64::MAX as u128) as u64);
        }
    }

    fn record_url_validation(&mut self, started: Option<Instant>) {
        Self::add(&mut self.url_validation, started);
    }

    fn record_tokenizer_prewarm_dispatch(&mut self, started: Option<Instant>) {
        Self::add(&mut self.tokenizer_prewarm_dispatch, started);
    }

    fn record_dns_resolution(&mut self, started: Option<Instant>) {
        Self::add(&mut self.dns_resolution, started);
    }

    fn record_client_construction(&mut self, started: Option<Instant>) {
        Self::add(&mut self.client_construction, started);
    }

    fn record_request_to_headers(&mut self, started: Option<Instant>) {
        Self::add(&mut self.request_to_headers, started);
    }

    fn record_body_read(&mut self, started: Option<Instant>) {
        Self::add(&mut self.body_read, started);
    }

    fn record_extraction(&mut self, started: Option<Instant>) {
        Self::add(&mut self.static_parse_extract_and_tokenize, started);
    }
}

#[derive(Serialize)]
struct FetchTimingReport {
    event: &'static str,
    schema_version: u8,
    total_us: u64,
    success: bool,
    error_code: Option<&'static str>,
    stages_us: FetchStageDurations,
    redirect_hops: usize,
    response_bytes: usize,
}

impl FetchTimingReport {
    fn new(
        total_us: u64,
        success: bool,
        error: Option<&str>,
        stages_us: FetchStageDurations,
        redirect_hops: usize,
        response_bytes: usize,
    ) -> Self {
        Self {
            event: "aerobrowse_fetch_timing",
            schema_version: 1,
            total_us,
            success,
            error_code: error.map(public_error_code),
            stages_us,
            redirect_hops,
            response_bytes,
        }
    }
}

fn text_document_type(value: &str) -> bool {
    let mime = value
        .split(';')
        .next()
        .unwrap_or_default()
        .trim()
        .to_ascii_lowercase();
    mime.is_empty()
        || mime.starts_with("text/")
        || (mime.starts_with("application/")
            && (matches!(
                mime.as_str(),
                "application/json" | "application/xml" | "application/javascript"
            ) || mime.ends_with("+json")
                || mime.ends_with("+xml")))
}

fn public_error_code(error: &str) -> &'static str {
    match error {
        "INVALID_URL" => "INVALID_URL",
        "BLOCKED_DESTINATION" => "BLOCKED_DESTINATION",
        "DNS_ERROR" => "DNS_ERROR",
        "TIMEOUT" => "TIMEOUT",
        "TRANSPORT_ERROR" => "TRANSPORT_ERROR",
        "NETWORK_ERROR" => "NETWORK_ERROR",
        "TOO_MANY_REDIRECTS" => "TOO_MANY_REDIRECTS",
        "INVALID_REDIRECT" => "INVALID_REDIRECT",
        "HTTP_ERROR" => "HTTP_ERROR",
        "INVALID_RESPONSE" => "INVALID_RESPONSE",
        "UNSUPPORTED_ENCODING" => "UNSUPPORTED_ENCODING",
        "UNSUPPORTED_CONTENT_TYPE" => "UNSUPPORTED_CONTENT_TYPE",
        "RESPONSE_TOO_LARGE" => "RESPONSE_TOO_LARGE",
        "TOKENIZER_ERROR" => "TOKENIZER_ERROR",
        "HTML_TOO_LARGE" => "HTML_TOO_LARGE",
        "PARSER_ERROR" => "PARSER_ERROR",
        _ => "OPERATION_FAILED",
    }
}

fn encode_timing_line(report: &FetchTimingReport) -> Result<Vec<u8>, serde_json::Error> {
    let mut line = serde_json::to_vec(report)?;
    line.push(b'\n');
    Ok(line)
}

fn emit_timing_report(report: &FetchTimingReport) {
    if let Ok(line) = encode_timing_line(report) {
        let mut stderr = std::io::stderr().lock();
        let _ = stderr.write_all(&line);
    }
}

fn stage_timing_requested() -> bool {
    std::env::var_os("AEROBROWSE_STAGE_TIMING").as_deref() == Some(std::ffi::OsStr::new("1"))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ContentEncoding {
    Identity,
    Gzip,
    Brotli,
}

impl ContentEncoding {
    fn from_headers(headers: &reqwest::header::HeaderMap) -> Result<Self, &'static str> {
        let mut values = headers.get_all(reqwest::header::CONTENT_ENCODING).iter();
        let Some(value) = values.next() else {
            return Ok(Self::Identity);
        };
        // Accept one coding only, whether the sender uses one field or several.
        if values.next().is_some() {
            return Err("UNSUPPORTED_ENCODING");
        }
        match value.as_bytes() {
            v if v.eq_ignore_ascii_case(b"identity") => Ok(Self::Identity),
            v if v.eq_ignore_ascii_case(b"gzip") => Ok(Self::Gzip),
            v if v.eq_ignore_ascii_case(b"br") => Ok(Self::Brotli),
            _ => Err("UNSUPPORTED_ENCODING"),
        }
    }

    fn decode(self, bytes: Vec<u8>) -> Result<Vec<u8>, &'static str> {
        match self {
            Self::Identity => Ok(bytes),
            Self::Gzip => decompress_bounded(flate2::bufread::MultiGzDecoder::new(&bytes[..])),
            Self::Brotli => {
                use brotli_decompressor::BrotliDecoderParameter::BROTLI_DECODER_PARAM_LARGE_WINDOW;
                let mut reader = brotli_decompressor::Decompressor::new(&bytes[..], 8192);
                // HTTP br uses the standard window, never the large-window extension.
                if !reader.set_parameter(BROTLI_DECODER_PARAM_LARGE_WINDOW, 0) {
                    return Err("INVALID_RESPONSE");
                }
                let decoded = decompress_bounded(&mut reader)?;
                // This reader reports buffered trailing data on the read after EOF.
                if !reader.get_ref().is_empty() || !matches!(reader.read(&mut [0]), Ok(0)) {
                    return Err("INVALID_RESPONSE");
                }
                Ok(decoded)
            }
        }
    }
}

fn decompress_bounded(mut decoder: impl Read) -> Result<Vec<u8>, &'static str> {
    let mut decoded = Vec::new();
    decoder
        .by_ref()
        .take(MAX_BYTES as u64)
        .read_to_end(&mut decoded)
        .map_err(|_| "INVALID_RESPONSE")?;
    // Probe EOF separately so an exact-limit body must still have a valid trailer.
    if decoder.read(&mut [0]).map_err(|_| "INVALID_RESPONSE")? != 0 {
        return Err("RESPONSE_TOO_LARGE");
    }
    Ok(decoded)
}

impl Default for TurboEngine {
    fn default() -> Self {
        Self {
            clients: PinnedClientPool::default(),
            allowed: Vec::new(),
            tokens: TokenCounter::indexed(),
            #[cfg(all(feature = "native-js", target_os = "linux"))]
            native_js: std::env::var_os("AEROBROWSE_EXPERIMENTAL_NATIVE_JS").as_deref()
                == Some(std::ffi::OsStr::new("1")),
        }
    }
}

impl TurboEngine {
    pub fn from_env() -> io::Result<Self> {
        let allowed = std::env::var("AEROBROWSE_ALLOW_NETWORKS")
            .unwrap_or_default()
            .split(',')
            .filter(|value| !value.is_empty())
            .map(|value| {
                value.parse::<IpNet>().map_err(|_| {
                    io::Error::new(io::ErrorKind::InvalidInput, "INVALID_RUNTIME_CONFIG")
                })
            })
            .collect::<io::Result<Vec<_>>>()?;
        Ok(Self {
            allowed,
            ..Self::default()
        })
    }

    pub(crate) fn for_python(allowed: Vec<IpNet>) -> Self {
        Self {
            clients: PinnedClientPool::default(),
            allowed,
            tokens: TokenCounter::Full,
            #[cfg(all(feature = "native-js", target_os = "linux"))]
            native_js: false,
        }
    }

    pub async fn fetch(&self, input: &str) -> Result<TurboResponse, String> {
        self.fetch_with_headers(input, None).await
    }

    pub async fn fetch_markdown(&self, input: &str, tokens: bool) -> Result<PrunedResult, String> {
        self.fetch_bounded(input, FetchMode::Markdown { tokens })
            .await
            .map(|page| page.pruned)
    }

    pub async fn fetch_with_headers(
        &self,
        input: &str,
        headers: Option<&HashMap<String, String>>,
    ) -> Result<TurboResponse, String> {
        self.fetch_bounded(input, FetchMode::Structured(headers))
            .await
    }

    async fn fetch_bounded(
        &self,
        input: &str,
        mode: FetchMode<'_>,
    ) -> Result<TurboResponse, String> {
        let profile = stage_timing_requested();
        let total_started = profile.then(Instant::now);
        let mut stages = FetchStageDurations::default();
        let mut redirect_hops = 0;
        let mut response_bytes = 0;
        let result = match tokio::time::timeout(
            DEADLINE,
            self.fetch_inner(
                input,
                &mut stages,
                profile,
                &mut redirect_hops,
                &mut response_bytes,
                mode,
            ),
        )
        .await
        {
            Ok(result) => result,
            Err(_) => Err("TIMEOUT".to_string()),
        };
        if profile {
            if let Some(total_started) = total_started {
                let total_us = total_started.elapsed().as_micros().min(u64::MAX as u128) as u64;
                let report = FetchTimingReport::new(
                    total_us,
                    result.is_ok(),
                    result.as_ref().err().map(String::as_str),
                    stages,
                    redirect_hops,
                    response_bytes,
                );
                emit_timing_report(&report);
            }
        }
        result
    }

    async fn fetch_inner(
        &self,
        input: &str,
        stages: &mut FetchStageDurations,
        profile: bool,
        redirect_hops: &mut usize,
        response_bytes: &mut usize,
        mode: FetchMode<'_>,
    ) -> Result<TurboResponse, String> {
        let start = Instant::now();
        let validation_started = profile.then(Instant::now);
        let parsed = security::parse_url_with_allowlist(input, &self.allowed);
        stages.record_url_validation(validation_started);
        let mut url = parsed?;
        let headers = match mode {
            FetchMode::Structured(headers) => headers,
            FetchMode::Markdown { .. } => None,
        };
        if matches!(mode, FetchMode::Structured(_)) && matches!(self.tokens, TokenCounter::Full) {
            let prewarm_started = profile.then(Instant::now);
            crate::tokenizer::prewarm();
            stages.record_tokenizer_prewarm_dispatch(prewarm_started);
        }
        for hop in 0..=5 {
            let dns_started = profile.then(Instant::now);
            let resolved = security::resolve_with_allowlist(&url, &self.allowed).await;
            stages.record_dns_resolution(dns_started);
            let mut addresses = resolved?;
            addresses.sort_unstable();
            addresses.dedup();
            let response = self
                .request_with_pinned_addresses(
                    &url,
                    &addresses,
                    stages,
                    profile,
                    headers,
                    PAGE_ENCODINGS,
                )
                .await?;
            if matches!(response.status().as_u16(), 301 | 302 | 303 | 307 | 308) {
                if hop == 5 {
                    return Err("TOO_MANY_REDIRECTS".into());
                }
                let location = response
                    .headers()
                    .get("location")
                    .ok_or("INVALID_REDIRECT")?
                    .to_str()
                    .map_err(|_| "INVALID_REDIRECT")?;
                url = self.redirect_target(&url, location, stages, profile)?;
                *redirect_hops += 1;
                continue;
            }
            let status_code = response.status().as_u16();
            if !response.status().is_success() {
                return Err("HTTP_ERROR".into());
            }
            #[cfg(all(feature = "native-js", target_os = "linux"))]
            let try_js = matches!(mode, FetchMode::Structured(_))
                && self.native_js
                && native_js::eligible_response(&response);
            let content_type = response
                .headers()
                .get(reqwest::header::CONTENT_TYPE)
                .map(|v| v.to_str().map_err(|_| "UNSUPPORTED_CONTENT_TYPE"))
                .transpose()?
                .unwrap_or_default();
            if !text_document_type(content_type) {
                return Err("UNSUPPORTED_CONTENT_TYPE".into());
            }
            let untyped = content_type
                .split(';')
                .next()
                .unwrap_or_default()
                .trim()
                .is_empty();
            let encoding = content_type
                .parse::<mime::Mime>()
                .ok()
                .and_then(|mime| {
                    mime.get_param(mime::CHARSET).and_then(|label| {
                        encoding_rs::Encoding::for_label(label.as_str().as_bytes())
                    })
                })
                .unwrap_or(encoding_rs::UTF_8);
            let bytes = read_bounded_body(response, stages, profile).await?;
            *response_bytes = (*response_bytes).saturating_add(bytes.len());
            if bytes.starts_with(b"%PDF-") || (untyped && bytes.iter().take(512).any(|&b| b == 0)) {
                return Err("UNSUPPORTED_CONTENT_TYPE".into());
            }
            let (html, _, _) = encoding.decode(&bytes);
            let extraction_started = profile.then(Instant::now);
            let pruned_result = match mode {
                FetchMode::Structured(_) => {
                    SemanticPruner::prune_with_tokens(&html, url.as_str(), &self.tokens)
                }
                FetchMode::Markdown { tokens } => SemanticPruner::prune_markdown(
                    &html,
                    url.as_str(),
                    tokens.then_some(&self.tokens),
                ),
            };
            stages.record_extraction(extraction_started);
            let pruned = pruned_result?;
            #[cfg(all(feature = "native-js", target_os = "linux"))]
            let pruned = if try_js && matches!(html, std::borrow::Cow::Borrowed(_)) {
                native_js::render(self, &url, &addresses, &html, pruned).await
            } else {
                pruned
            };
            let needs_fidelity = pruned.needs_fidelity;
            return Ok(TurboResponse {
                pruned,
                elapsed_ms: start.elapsed().as_millis(),
                needs_fidelity,
                url: url.to_string(),
                status_code,
            });
        }
        Err("TOO_MANY_REDIRECTS".into())
    }

    fn redirect_target(
        &self,
        base: &url::Url,
        location: &str,
        stages: &mut FetchStageDurations,
        profile: bool,
    ) -> Result<url::Url, String> {
        let next = base.join(location).map_err(|_| "INVALID_REDIRECT")?;
        let validation_started = profile.then(Instant::now);
        let parsed = security::parse_url_with_allowlist(next.as_str(), &self.allowed);
        stages.record_url_validation(validation_started);
        parsed
    }

    async fn request_with_pinned_addresses(
        &self,
        url: &url::Url,
        addresses: &[SocketAddr],
        stages: &mut FetchStageDurations,
        profile: bool,
        headers: Option<&HashMap<String, String>>,
        accept_encoding: &'static str,
    ) -> Result<reqwest::Response, String> {
        let host = url
            .host_str()
            .ok_or("INVALID_URL")?
            .trim_matches(['[', ']']);
        let client_started = profile.then(Instant::now);
        let client_result = self.clients.get_or_create(url.origin(), addresses, || {
            // Automatic redirects are off. Re-select by origin (including scheme)
            // on every hop, even when the host and pinned port stay the same.
            reqwest::Client::builder()
                .user_agent(concat!(
                    "AeroBrowse/",
                    env!("CARGO_PKG_VERSION"),
                    " (+",
                    env!("CARGO_PKG_REPOSITORY"),
                    ")"
                ))
                .tls_built_in_root_certs(url.scheme() == "https")
                // Keep wire headers and limits intact even if another dependency
                // enables reqwest's automatic decoding through feature unification.
                .no_gzip()
                .no_brotli()
                .no_deflate()
                .no_zstd()
                .no_proxy()
                .redirect(Policy::none())
                .timeout(DEADLINE)
                .connect_timeout(std::time::Duration::from_secs(5))
                .resolve_to_addrs(host, addresses)
                .build()
                .map_err(|_| "TRANSPORT_ERROR".to_string())
        });
        stages.record_client_construction(client_started);
        let client = client_result?;
        let request_started = profile.then(Instant::now);
        let mut request = client
            .get(url.clone())
            .header("Accept-Encoding", accept_encoding);
        if let Some(headers) = headers {
            for (key, value) in headers {
                if matches!(
                    key.to_ascii_lowercase().as_str(),
                    "accept" | "accept-language" | "content-type" | "user-agent"
                ) {
                    request = request.header(key, value);
                }
            }
        }
        let response = request
            .send()
            .await
            .map_err(|_| "NETWORK_ERROR".to_string());
        stages.record_request_to_headers(request_started);
        response
    }
}

async fn read_bounded_body(
    mut response: reqwest::Response,
    stages: &mut FetchStageDurations,
    profile: bool,
) -> Result<Vec<u8>, String> {
    let body_started = profile.then(Instant::now);
    let result = async {
        let encoding = ContentEncoding::from_headers(response.headers())?;
        if response
            .content_length()
            .is_some_and(|n| n > MAX_BYTES as u64)
        {
            return Err("RESPONSE_TOO_LARGE".into());
        }
        let mut bytes = Vec::new();
        while let Some(chunk) = response.chunk().await.map_err(|_| "NETWORK_ERROR")? {
            if chunk.len() > MAX_BYTES - bytes.len() {
                return Err("RESPONSE_TOO_LARGE".into());
            }
            bytes.extend_from_slice(&chunk);
        }
        encoding.decode(bytes).map_err(String::from)
    }
    .await;
    stages.record_body_read(body_started);
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};

    #[test]
    fn redirect_revalidates_scheme_host_port_and_userinfo() {
        let engine = TurboEngine::default();
        let base = security::parse_url("http://example.test/start").unwrap();
        let target = |location| {
            engine.redirect_target(&base, location, &mut FetchStageDurations::default(), false)
        };
        for (location, expected) in [
            ("https://example.test/", "https://example.test/"),
            ("//cdn.example.test/files", "http://cdn.example.test/files"),
            ("http://example.test:8080/", "http://example.test:8080/"),
        ] {
            assert_eq!(target(location).unwrap().as_str(), expected, "{location}");
        }
        for (location, code) in [
            ("ftp://example.test/file", "INVALID_URL"),
            ("//service.internal/", "BLOCKED_DESTINATION"),
            ("https://[::1]:8443/", "BLOCKED_DESTINATION"),
            ("http://example.test:65536/", "INVALID_REDIRECT"),
            ("https://user@example.test/", "INVALID_URL"),
            ("//user:password@example.test/", "INVALID_URL"),
        ] {
            assert_eq!(target(location).unwrap_err(), code, "{location}");
        }
    }

    #[test]
    fn redirect_reapplies_the_configured_network_allowlist_on_each_hop() {
        let engine = TurboEngine {
            allowed: vec!["127.0.0.1/32".parse().unwrap()],
            ..TurboEngine::default()
        };
        let mut stages = FetchStageDurations::default();
        let start = security::parse_url("https://example.test/").unwrap();
        let allowed = "https://127.0.0.1:8443/page";
        let next = engine
            .redirect_target(&start, allowed, &mut stages, false)
            .unwrap();
        assert_eq!(next.as_str(), allowed);
        assert_eq!(
            engine
                .redirect_target(&next, "//127.0.0.2:8443/", &mut stages, false)
                .unwrap_err(),
            "BLOCKED_DESTINATION"
        );
    }

    #[test]
    fn redirect_normalizes_each_hop_and_keeps_encoded_path_and_query() {
        let engine = TurboEngine::default();
        let mut current = security::parse_url("https://example.test/docs/start").unwrap();
        for (location, expected) in [
            ("../a%20b?q=%2B#part", "https://example.test/a%20b?q=%2B"),
            (
                "HTTPS://BÜCHER.example:443/./a/",
                "https://xn--bcher-kva.example/a/",
            ),
            (
                "%E2%82%AC#price",
                "https://xn--bcher-kva.example/a/%E2%82%AC",
            ),
        ] {
            current = engine
                .redirect_target(
                    &current,
                    location,
                    &mut FetchStageDurations::default(),
                    false,
                )
                .unwrap();
            assert_eq!(current.as_str(), expected, "{location}");
        }
    }

    #[tokio::test]
    async fn user_agent_is_a_per_request_default_on_a_pooled_client() {
        use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};

        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}/", listener.local_addr().unwrap());
        let server = tokio::spawn(async move {
            let (stream, _) = listener.accept().await.unwrap();
            let mut stream = BufReader::new(stream);
            let mut agents = Vec::new();
            for _ in 0..3 {
                let mut request = String::new();
                while !request.ends_with("\r\n\r\n") {
                    assert!(stream.read_line(&mut request).await.unwrap() > 0);
                }
                agents.push(
                    request
                        .lines()
                        .filter_map(|line| {
                            let (name, value) = line.split_once(':')?;
                            name.eq_ignore_ascii_case("user-agent")
                                .then(|| value.trim().to_owned())
                        })
                        .collect::<Vec<_>>(),
                );
                stream
                    .get_mut()
                    .write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
                    .await
                    .unwrap();
            }
            agents
        });
        let engine = TurboEngine {
            allowed: vec!["127.0.0.1/32".parse().unwrap()],
            ..TurboEngine::default()
        };
        let headers = HashMap::from([("uSeR-aGeNt".into(), "ExampleReader/1".into())]);
        engine.fetch_markdown(&url, false).await.unwrap();
        engine
            .fetch_with_headers(&url, Some(&headers))
            .await
            .unwrap();
        engine.fetch(&url).await.unwrap();
        let default = concat!(
            "AeroBrowse/",
            env!("CARGO_PKG_VERSION"),
            " (+https://github.com/k39139215-gif/aerobrowse)"
        );
        assert_eq!(
            server.await.unwrap(),
            [[default], ["ExampleReader/1"], [default]]
        );
    }

    #[tokio::test]
    async fn timing_hook_measures_an_owned_delayed_response_and_redacts_it() {
        use tokio::io::{AsyncReadExt, AsyncWriteExt};

        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let server = tokio::spawn(async move {
            let (mut stream, _) = listener.accept().await.unwrap();
            let mut request = Vec::new();
            let mut chunk = [0; 512];
            while !request.windows(4).any(|window| window == b"\r\n\r\n") {
                let count = stream.read(&mut chunk).await.unwrap();
                assert!(count > 0 && request.len() + count <= 8192);
                request.extend_from_slice(&chunk[..count]);
            }
            tokio::time::sleep(std::time::Duration::from_millis(50)).await;
            stream
                .write_all(
                    b"HTTP/1.1 200 OK\r\nContent-Length: 41\r\nConnection: close\r\n\r\nOwned fixture body with a private marker.",
                )
                .await
                .unwrap();
        });

        let url = url::Url::parse("http://fixture.invalid/private-path?token=secret").unwrap();
        assert_eq!(
            security::parse_url(&format!("http://{address}/"))
                .unwrap_err()
                .as_str(),
            "BLOCKED_DESTINATION"
        );
        let mut stages = FetchStageDurations::default();
        let engine = TurboEngine::default();
        let response = engine
            .request_with_pinned_addresses(
                &url,
                &[address],
                &mut stages,
                true,
                None,
                PAGE_ENCODINGS,
            )
            .await
            .unwrap();
        assert_eq!(response.status().as_u16(), 200);
        let bytes = read_bounded_body(response, &mut stages, true)
            .await
            .unwrap();
        let html = String::from_utf8_lossy(&bytes);
        let extraction_started = Some(Instant::now());
        let pruned = SemanticPruner::prune(&html, url.as_str()).unwrap();
        stages.record_extraction(extraction_started);
        let report = FetchTimingReport::new(50_000, true, None, stages, 0, bytes.len());
        let line = encode_timing_line(&report).unwrap();
        assert_eq!(line.last(), Some(&b'\n'));
        let json = String::from_utf8(line).unwrap();

        assert!(report.stages_us.request_to_headers >= 40_000);
        assert_eq!(report.response_bytes, 41);
        assert_eq!(pruned.title, "Untitled Page");
        assert!(!json.contains("fixture.invalid"));
        assert!(!json.contains("private-path"));
        assert!(!json.contains("secret"));
        assert!(!json.contains("private marker"));
        assert_eq!(
            serde_json::from_str::<serde_json::Value>(&json).unwrap()["stages_us"]
                ["request_to_headers"],
            report.stages_us.request_to_headers
        );
        server.await.unwrap();
    }

    #[test]
    fn pinned_client_pool_reuses_only_the_same_validated_route() {
        let pool = PinnedClientPool::default();
        let builds = AtomicUsize::new(0);
        let address: SocketAddr = "203.0.113.8:443".parse().unwrap();
        let make = || {
            builds.fetch_add(1, Ordering::SeqCst);
            reqwest::Client::builder()
                .build()
                .map_err(|_| "TRANSPORT_ERROR".to_string())
        };

        let origin = |url| url::Url::parse(url).unwrap().origin();
        let _first = pool
            .get_or_create(origin("https://example.test"), &[address], make)
            .unwrap();
        let _same_route = pool
            .get_or_create(origin("https://example.test"), &[address], make)
            .unwrap();
        let changed_route: SocketAddr = "203.0.113.9:443".parse().unwrap();
        let _new_route = pool
            .get_or_create(origin("https://example.test"), &[changed_route], make)
            .unwrap();
        let _different_host = pool
            .get_or_create(origin("https://other.test"), &[address], make)
            .unwrap();

        let _http_same_port = pool
            .get_or_create(origin("http://example.test:443"), &[address], make)
            .unwrap();
        assert_eq!(builds.load(Ordering::SeqCst), 4);
        assert_eq!(pool.len(), 4);
    }

    #[test]
    fn pinned_client_pool_never_keeps_more_than_sixteen_routes() {
        let pool = PinnedClientPool::default();
        for index in 0..(MAX_CACHED_CLIENTS + 8) {
            let address: SocketAddr = format!("203.0.113.{}:443", index + 1).parse().unwrap();
            pool.get_or_create(
                url::Url::parse("https://bounded.test").unwrap().origin(),
                &[address],
                || {
                    reqwest::Client::builder()
                        .build()
                        .map_err(|_| "TRANSPORT_ERROR".to_string())
                },
            )
            .unwrap();
        }
        assert_eq!(pool.len(), MAX_CACHED_CLIENTS);
    }

    #[test]
    fn session_success_preserves_the_full_table_and_json_line_framing() {
        let url = "https://example.org/orders";
        let html = r#"<table><tr><th>Order</th><th>Note</th></tr>
            <tr><td>PO-1000</td><td>"東京" 📦</td></tr></table>"#;
        let pruned =
            SemanticPruner::prune_with_tokens(html, url, &TokenCounter::indexed()).unwrap();
        assert!(pruned.markdown.contains('\n'));
        let response = TurboResponse {
            needs_fidelity: pruned.needs_fidelity,
            pruned,
            elapsed_ms: 123,
            url: url.into(),
            status_code: 200,
        };
        let expected = serde_json::json!({"success": true, "result": &response});
        let line = encode_session_line(Ok(response)).unwrap();
        assert_eq!(line.last(), Some(&b'\n'));
        assert!(!line[..line.len() - 1].contains(&b'\n'));
        let actual: serde_json::Value = serde_json::from_slice(&line).unwrap();
        assert_eq!(
            actual["result"]["pruned"]["tables"][0]["rows"][1][1]["text"],
            "\"東京\" 📦"
        );
        assert_eq!(actual, expected);
    }

    #[tokio::test]
    async fn turbo_session_returns_one_bounded_json_response_per_request() {
        use tokio::io::{AsyncReadExt, AsyncWriteExt};

        let (mut input_writer, input_reader) = tokio::io::duplex(128);
        input_writer
            .write_all(b"{\"url\":\"not-a-url\"}\n{\"url\":\"\"}\n")
            .await
            .unwrap();
        input_writer.shutdown().await.unwrap();
        let (output_writer, mut output_reader) = tokio::io::duplex(1024);
        run_session(tokio::io::BufReader::new(input_reader), output_writer)
            .await
            .unwrap();
        let mut output = Vec::new();
        output_reader.read_to_end(&mut output).await.unwrap();
        let lines = String::from_utf8(output).unwrap();
        let responses = lines.lines().collect::<Vec<_>>();
        assert_eq!(responses.len(), 2);
        for response in responses {
            let value: serde_json::Value = serde_json::from_str(response).unwrap();
            assert_eq!(value["success"], false);
            assert_eq!(value["error"]["code"], "INVALID_URL");
            assert_eq!(value["error"]["message"], "Operation failed");
        }
    }

    #[test]
    fn timing_error_is_an_allowlisted_code_and_preserves_tokenizer_failure() {
        let stages = FetchStageDurations::default();
        let report = FetchTimingReport::new(123, false, Some("TOKENIZER_ERROR"), stages, 0, 0);
        let serialized = String::from_utf8(encode_timing_line(&report).unwrap()).unwrap();
        assert!(serialized.contains("TOKENIZER_ERROR"));
        assert!(!serialized.contains("tokenizer vocabulary secret"));

        let report = FetchTimingReport::new(
            123,
            false,
            Some("arbitrary host-sensitive error text"),
            FetchStageDurations::default(),
            0,
            0,
        );
        assert_eq!(report.error_code, Some("OPERATION_FAILED"));
    }
}

#[cfg(test)]
mod compression_tests;
