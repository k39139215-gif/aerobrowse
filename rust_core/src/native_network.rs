//! One-hop broker: actual sockets use only validated, pinned addresses.
use crate::security::{self, DEADLINE};
use base64::{engine::general_purpose::STANDARD, Engine};
use ipnet::IpNet;
use reqwest::{redirect::Policy, Method};
use serde_json::{json, Value};
use std::net::{IpAddr, SocketAddr};
use std::sync::Mutex;

const MAX_BODY_BYTES: usize = 17 * 1024 * 1024;
const MAX_RESPONSE_BYTES: usize = 16 * 1024 * 1024;

type ClientKey = (String, Vec<SocketAddr>);

pub struct NetworkPolicy {
    allowed: Vec<IpNet>,
    clients: Mutex<std::collections::HashMap<ClientKey, reqwest::Client>>,
    authorization: Mutex<Option<(String, String)>>,
}
impl NetworkPolicy {
    #[cfg(target_os = "linux")]
    pub fn from_environment() -> Result<Self, String> {
        let raw = std::env::var("AEROBROWSE_NATIVE_ALLOW_NETWORKS").unwrap_or_default();
        if raw.len() > 4096 {
            return Err("INVALID_RUNTIME_CONFIG".into());
        }
        let allowed = raw
            .split(',')
            .filter(|s| !s.is_empty())
            .map(|s| s.parse().map_err(|_| "INVALID_RUNTIME_CONFIG".to_string()))
            .collect::<Result<Vec<IpNet>, _>>()?;
        Ok(Self {
            allowed,
            clients: Mutex::new(std::collections::HashMap::new()),
            authorization: Mutex::new(None),
        })
    }
    pub async fn authorization(&self, origin: &str, value: Option<&str>) -> Result<Value, String> {
        let (_, authority_and_path) = origin.split_once("://").ok_or("INVALID_ARGUMENT")?;
        let path_start = authority_and_path
            .find(['/', '?', '#'])
            .unwrap_or(authority_and_path.len());
        if authority_and_path[..path_start].contains('@')
            || !matches!(&authority_and_path[path_start..], "" | "/")
        {
            return Err("INVALID_ARGUMENT".into());
        }
        let parsed = url::Url::parse(origin).map_err(|_| "INVALID_ARGUMENT")?;
        if parsed.path() != "/"
            || parsed.query().is_some()
            || parsed.fragment().is_some()
            || !parsed.username().is_empty()
            || parsed.password().is_some()
        {
            return Err("INVALID_ARGUMENT".into());
        }
        if value.is_some_and(|value| {
            value.is_empty()
                || value.len() > 8192
                || !value.is_ascii()
                || value.bytes().any(|byte| byte.is_ascii_control())
        }) {
            return Err("INVALID_ARGUMENT".into());
        }
        let url = self.parse(origin)?;
        self.addresses(&url).await?;
        let origin = url.origin().ascii_serialization();
        let mut authorization = self.authorization.lock().map_err(|_| "TRANSPORT_ERROR")?;
        if let Some(value) = value {
            *authorization = Some((origin.clone(), value.to_owned()));
        } else if authorization
            .as_ref()
            .is_some_and(|(stored, _)| stored == &origin)
        {
            *authorization = None;
        }
        let configured = authorization
            .as_ref()
            .is_some_and(|(stored, _)| stored == &origin);
        Ok(json!({"success":true,"origin":origin,"configured":configured}))
    }
    pub fn parse(&self, raw: &str) -> Result<url::Url, String> {
        // Syntax checks are identical to native Turbo. Only explicit operator CIDRs
        // can permit a destination which the public policy would reject.
        match security::parse_url(raw) {
            Ok(url) => Ok(url),
            Err(code) if code == "BLOCKED_DESTINATION" => {
                let url = url::Url::parse(raw).map_err(|_| "INVALID_URL")?;
                let host = url
                    .host_str()
                    .ok_or("INVALID_URL")?
                    .trim_matches(['[', ']']);
                let ip = host.parse::<IpAddr>().map_err(|_| "BLOCKED_DESTINATION")?;
                if self.allowed.iter().any(|network| network.contains(&ip)) {
                    Ok(url)
                } else {
                    Err(code)
                }
            }
            Err(code) => Err(code),
        }
    }
    fn permitted(&self, ip: IpAddr) -> bool {
        security::public_ip(ip) || self.allowed.iter().any(|network| network.contains(&ip))
    }
    async fn addresses(&self, url: &url::Url) -> Result<Vec<SocketAddr>, String> {
        let host = url
            .host_str()
            .ok_or("INVALID_URL")?
            .trim_matches(['[', ']']);
        let port = url.port_or_known_default().ok_or("INVALID_URL")?;
        let addresses = if let Ok(ip) = host.parse::<IpAddr>() {
            vec![SocketAddr::new(ip, port)]
        } else {
            tokio::net::lookup_host((host, port))
                .await
                .map_err(|_| "DNS_ERROR")?
                .collect()
        };
        if addresses.is_empty() {
            return Err("DNS_ERROR".into());
        }
        if !addresses.iter().all(|address| self.permitted(address.ip())) {
            return Err("BLOCKED_DESTINATION".into());
        }
        Ok(addresses)
    }
    pub async fn socket_destination(
        &self,
        raw: &str,
        origin: &str,
    ) -> Result<(url::Url, Vec<SocketAddr>), String> {
        let target = self.socket_url(raw, origin)?;
        let addresses = self.addresses(&target).await?;
        Ok((target, addresses))
    }
    pub fn socket_url(&self, raw: &str, origin: &str) -> Result<url::Url, String> {
        if raw.len() > 8192
            || raw
                .chars()
                .any(|c| c.is_control() || c.is_whitespace() || c == '\\')
        {
            return Err("INVALID_URL".into());
        }
        let mut target = url::Url::parse(raw).map_err(|_| "INVALID_URL")?;
        let scheme = match target.scheme() {
            "ws" => "http",
            "wss" => "https",
            _ => return Err("INVALID_URL".into()),
        };
        if target.fragment().is_some() {
            return Err("INVALID_URL".into());
        }
        target.set_scheme(scheme).map_err(|_| "INVALID_URL")?;
        let target = self.parse(target.as_str())?;
        let page = self.parse(origin)?;
        if target.origin() != page.origin() {
            return Err("BLOCKED_DESTINATION".into());
        }
        Ok(target)
    }
    pub fn socket_authorization(&self, url: &url::Url) -> Result<Option<String>, String> {
        Ok(self
            .authorization
            .lock()
            .map_err(|_| "TRANSPORT_ERROR")?
            .as_ref()
            .filter(|(origin, _)| origin == &url.origin().ascii_serialization())
            .map(|(_, value)| value.clone()))
    }
    pub async fn fulfill(&self, event: &Value) -> Result<Value, String> {
        tokio::time::timeout(DEADLINE, self.exchange(event))
            .await
            .map_err(|_| "TIMEOUT".to_string())?
    }
    async fn exchange(&self, event: &Value) -> Result<Value, String> {
        let request = event.get("request").ok_or("INVALID_REQUEST")?;
        let url = self.parse(request["url"].as_str().ok_or("INVALID_URL")?)?;
        let mut addresses = self.addresses(&url).await?;
        addresses.sort();
        let host = url
            .host_str()
            .ok_or("INVALID_URL")?
            .trim_matches(['[', ']']);
        let key = (url.origin().ascii_serialization(), addresses.clone());
        let cached = self
            .clients
            .lock()
            .map_err(|_| "TRANSPORT_ERROR")?
            .get(&key)
            .cloned();
        let client = if let Some(client) = cached {
            client
        } else {
            let client = reqwest::Client::builder()
                .no_proxy()
                .redirect(Policy::none())
                .timeout(DEADLINE)
                .connect_timeout(std::time::Duration::from_secs(5))
                .resolve_to_addrs(host, &addresses)
                .build()
                .map_err(|_| "TRANSPORT_ERROR")?;
            let mut clients = self.clients.lock().map_err(|_| "TRANSPORT_ERROR")?;
            if clients.len() < 16 {
                clients.insert(key, client.clone());
            }
            client
        };
        let method = request["method"].as_str().ok_or("INVALID_REQUEST")?;
        if !["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"].contains(&method) {
            return Err("INVALID_REQUEST".into());
        }
        let body = if let Some(entries) = request["postDataEntries"].as_array() {
            let mut body = Vec::new();
            for entry in entries {
                let encoded = entry["bytes"].as_str().ok_or("INVALID_REQUEST")?;
                if encoded.len() > MAX_BODY_BYTES * 2 {
                    return Err("REQUEST_TOO_LARGE".into());
                }
                let bytes = STANDARD.decode(encoded).map_err(|_| "INVALID_REQUEST")?;
                if body.len() + bytes.len() > MAX_BODY_BYTES {
                    return Err("REQUEST_TOO_LARGE".into());
                }
                body.extend(bytes);
            }
            body
        } else if let Some(text) = request["postData"].as_str() {
            text.as_bytes().to_vec()
        } else if request["hasPostData"].as_bool() == Some(true) {
            return Err("UNSUPPORTED_CAPABILITY".into());
        } else {
            Vec::new()
        };
        if body.len() > MAX_BODY_BYTES {
            return Err("REQUEST_TOO_LARGE".into());
        }
        let mut outgoing = client
            .request(
                Method::from_bytes(method.as_bytes()).map_err(|_| "INVALID_REQUEST")?,
                url.clone(),
            )
            .header("Accept-Encoding", "identity");
        if let Some(headers) = request["headers"].as_object() {
            if headers.len() > 128 {
                return Err("INVALID_REQUEST".into());
            }
            for (name, value) in headers {
                let name = name.to_ascii_lowercase();
                if [
                    "accept",
                    "accept-language",
                    "content-type",
                    "user-agent",
                    "cookie",
                    "origin",
                    "referer",
                    "sec-fetch-site",
                    "sec-fetch-mode",
                    "sec-fetch-dest",
                    "sec-fetch-user",
                    "range",
                    "if-range",
                ]
                .contains(&name.as_str())
                {
                    let value = value.as_str().ok_or("INVALID_REQUEST")?;
                    if value.len() > 8192 || value.contains(['\r', '\n', '\0']) {
                        return Err("INVALID_REQUEST".into());
                    }
                    outgoing = outgoing.header(&name, value);
                }
            }
        }
        if let Some((origin, value)) = self
            .authorization
            .lock()
            .map_err(|_| "TRANSPORT_ERROR")?
            .as_ref()
        {
            if origin == &url.origin().ascii_serialization() {
                outgoing = outgoing.header(reqwest::header::AUTHORIZATION, value);
            }
        }
        let mut response = outgoing
            .body(body)
            .send()
            .await
            .map_err(|_| "NETWORK_ERROR")?;
        if response
            .content_length()
            .is_some_and(|n| n > MAX_RESPONSE_BYTES as u64)
        {
            return Err("RESPONSE_TOO_LARGE".into());
        }
        if response
            .headers()
            .get("content-encoding")
            .is_some_and(|v| !v.as_bytes().eq_ignore_ascii_case(b"identity"))
        {
            return Err("UNSUPPORTED_ENCODING".into());
        }
        if matches!(response.status().as_u16(), 301 | 302 | 303 | 307 | 308) {
            let next = response
                .headers()
                .get("location")
                .ok_or("INVALID_REDIRECT")?
                .to_str()
                .map_err(|_| "INVALID_REDIRECT")?;
            let next = url.join(next).map_err(|_| "INVALID_REDIRECT")?;
            let checked = self.parse(next.as_str())?;
            self.addresses(&checked).await?;
        }
        let mut headers = Vec::new();
        let mut header_bytes = 0;
        for (name, value) in response.headers() {
            if [
                "content-length",
                "transfer-encoding",
                "connection",
                "content-encoding",
                "authorization",
                "proxy-authorization",
            ]
            .contains(&name.as_str())
            {
                continue;
            }
            let value = value.to_str().map_err(|_| "INVALID_RESPONSE")?;
            header_bytes += name.as_str().len() + value.len();
            if header_bytes > 32768 {
                return Err("INVALID_RESPONSE".into());
            }
            headers.push(json!({"name":name.as_str(), "value":value}));
        }
        let status = response.status().as_u16();
        let mut body = Vec::new();
        while let Some(chunk) = response.chunk().await.map_err(|_| "NETWORK_ERROR")? {
            if body.len() + chunk.len() > MAX_RESPONSE_BYTES {
                return Err("RESPONSE_TOO_LARGE".into());
            }
            body.extend_from_slice(&chunk);
        }
        Ok(
            json!({"requestId":event["requestId"], "responseCode":status,"responseHeaders":headers,"body":STANDARD.encode(body)}),
        )
    }
}
#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn broker_accepts_identity_case_variants_and_rejects_other_encodings() {
        use tokio::io::{AsyncReadExt, AsyncWriteExt};

        let policy = NetworkPolicy {
            allowed: vec!["127.0.0.1/32".parse().unwrap()],
            clients: Mutex::default(),
            authorization: Mutex::default(),
        };
        let mut failures = Vec::new();
        for encoding in [
            None,
            Some("identity"),
            Some("IDENTITY"),
            Some("Identity"),
            Some("iDeNtItY"),
            Some("gzip"),
            Some("identity,gzip"),
            Some("unknown"),
        ] {
            let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
            let address = listener.local_addr().unwrap();
            let server = tokio::spawn(async move {
                let (mut socket, _) = listener.accept().await.unwrap();
                let mut request = Vec::new();
                let mut buffer = [0; 1024];
                while !request.windows(4).any(|w| w == b"\r\n\r\n") {
                    let read = socket.read(&mut buffer).await.unwrap();
                    assert!(read > 0 && request.len() + read <= 8192);
                    request.extend_from_slice(&buffer[..read]);
                }
                let header = encoding
                    .map(|value| format!("Content-Encoding: {value}\r\n"))
                    .unwrap_or_default();
                socket.write_all(format!("HTTP/1.1 200 OK\r\nContent-Length: 7\r\n{header}Connection: close\r\n\r\npayload").as_bytes()).await.unwrap();
            });
            let result = policy
                .fulfill(&json!({
                    "requestId": "owned-encoding-test",
                    "request": {"url": format!("http://{address}/"), "method": "GET"}
                }))
                .await;
            tokio::time::timeout(std::time::Duration::from_secs(5), server)
                .await
                .expect("owned HTTP server exceeded its deadline")
                .unwrap();
            if encoding.is_none_or(|value| value.eq_ignore_ascii_case("identity")) {
                match result {
                    Ok(response) => {
                        assert_eq!(response["responseCode"], 200);
                        assert_eq!(response["requestId"], "owned-encoding-test");
                        assert_eq!(
                            STANDARD.decode(response["body"].as_str().unwrap()).unwrap(),
                            b"payload"
                        );
                        assert!(response["responseHeaders"]
                            .as_array()
                            .unwrap()
                            .iter()
                            .all(|header| header["name"] != "content-encoding"));
                    }
                    Err(error) => failures.push(format!("{encoding:?}: {error}")),
                }
            } else {
                assert_eq!(result.unwrap_err(), "UNSUPPORTED_ENCODING", "{encoding:?}");
            }
        }
        assert!(failures.is_empty(), "{}", failures.join("; "));
    }
    #[test]
    fn socket_origins_require_canonical_scheme_host_and_port() {
        let policy = NetworkPolicy {
            allowed: vec![],
            clients: Mutex::default(),
            authorization: Mutex::default(),
        };
        assert!(policy
            .socket_url("wss://example.com:443/echo", "https://example.com")
            .is_ok());
        for raw in [
            "ws://example.com/echo",
            "wss://example.com:444/echo",
            "wss://other.example.com/echo",
            "wss://example.com.attacker.org/echo",
            "wss://user:secret@example.com/echo",
            "wss://example.com/echo#fragment",
            "wss://169.254.169.254/echo",
        ] {
            assert!(
                policy.socket_url(raw, "https://example.com").is_err(),
                "{raw}"
            );
        }
        assert!(policy.socket_url("wss://example.com/echo", "null").is_err());
    }
    #[tokio::test]
    async fn authorization_is_validated_replaced_and_cleared_by_origin() {
        let policy = NetworkPolicy {
            allowed: vec!["127.0.0.1/32".parse().expect("test network")],
            clients: Mutex::default(),
            authorization: Mutex::default(),
        };
        let secret = "Bearer test-secret";
        let result = policy
            .authorization("http://127.0.0.1:8080/", Some(secret))
            .await
            .unwrap();
        assert_eq!(result["origin"], "http://127.0.0.1:8080");
        assert_eq!(result["configured"], true);
        assert!(!result.to_string().contains(secret));
        assert_eq!(
            policy
                .authorization("http://127.0.0.1:8081", None)
                .await
                .unwrap()["configured"],
            false
        );
        assert_eq!(
            policy.authorization.lock().unwrap().as_ref().unwrap().0,
            "http://127.0.0.1:8080"
        );
        policy
            .authorization("https://127.0.0.1:8080", Some("Basic replacement"))
            .await
            .unwrap();
        assert_eq!(
            policy.authorization.lock().unwrap().as_ref().unwrap().0,
            "https://127.0.0.1:8080"
        );
        assert_eq!(
            policy
                .authorization("https://127.0.0.1:8080", None)
                .await
                .unwrap()["configured"],
            false
        );
        assert!(policy.authorization.lock().unwrap().is_none());
        for origin in [
            "http://127.0.0.1/path",
            "http://127.0.0.1/path/..",
            "http://127.0.0.1?query",
            "http://127.0.0.1#fragment",
            "http://user:password@127.0.0.1",
            "http://@127.0.0.1",
            "file:///",
            "http://127.0.0.2",
        ] {
            assert!(policy.authorization(origin, Some(secret)).await.is_err());
        }
        for value in [
            "",
            "Bearer x\r\nInjected: y",
            "Bearer x\t",
            "Bearer \u{7f}",
            "Bearer \u{e9}",
            &"x".repeat(8193),
        ] {
            assert!(policy
                .authorization("http://127.0.0.1", Some(value))
                .await
                .is_err());
        }
        assert!(policy.authorization.lock().unwrap().is_none());
    }
    #[test]
    fn defaults_deny_private_and_explicit_cidrs_are_narrow() {
        let policy = NetworkPolicy {
            allowed: vec![],
            clients: Mutex::default(),
            authorization: Mutex::default(),
        };
        for url in [
            "http://127.0.0.1",
            "http://[::1]",
            "http://169.254.169.254",
            "file:///etc/passwd",
            "http://2130706433",
        ] {
            assert!(policy.parse(url).is_err());
        }
        let policy = NetworkPolicy {
            allowed: vec!["127.0.0.1/32".parse().expect("test network")],
            clients: Mutex::default(),
            authorization: Mutex::default(),
        };
        assert!(policy.parse("http://127.0.0.1/a").is_ok());
        for url in [
            "http://127.0.0.2",
            "http://user:secret@127.0.0.1",
            "http://127.0.0.1/\n",
        ] {
            assert!(policy.parse(url).is_err());
        }
    }
}
