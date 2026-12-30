use serde_json::{json, Value};
use std::collections::VecDeque;

const BUFFER_LIMIT: usize = 256;
const TEXT_LIMIT: usize = 2048;

#[derive(Default)]
pub(super) struct PageDiagnostics {
    pub(super) frame_id: String,
    // Network.requestWillBeSent can precede both navigation acknowledgement
    // and commit. Keep the rendering document separate from the request log.
    pub(super) frame_loader: String,
    pub(super) navigating_to: Option<String>,
    loader_id: String,
    requests: VecDeque<NetworkRequest>,
    messages: VecDeque<Value>,
    requests_dropped: u64,
    messages_dropped: u64,
}

struct NetworkRequest {
    id: String,
    entry: Value,
    status: Value,
}

pub(super) fn diagnostic_limit(request: &Value) -> Result<usize, String> {
    match request.get("limit") {
        None => Ok(50),
        Some(value) => value
            .as_u64()
            .filter(|limit| (1..=100).contains(limit))
            .map(|limit| limit as usize)
            .ok_or_else(|| "INVALID_ARGUMENT".into()),
    }
}

fn bounded_text(text: &str) -> String {
    text.chars().take(TEXT_LIMIT).collect()
}

fn sanitize_url(raw: &str) -> String {
    let Ok(mut url) = url::Url::parse(raw) else {
        return "[redacted]".into();
    };
    if !matches!(url.scheme(), "http" | "https") {
        return "[redacted]".into();
    }
    let _ = url.set_username("");
    let _ = url.set_password(None);
    url.set_query(None);
    url.set_fragment(None);
    bounded_text(url.as_str())
}

impl PageDiagnostics {
    fn document(&mut self, loader: &str) {
        if !loader.is_empty() && loader != self.loader_id {
            self.loader_id = loader.into();
            self.requests.clear();
            self.messages.clear();
            self.requests_dropped = 0;
            self.messages_dropped = 0;
        }
    }

    pub(super) fn event(&mut self, method: &str, params: &Value) {
        match method {
            "Page.frameNavigated" if params["frame"].get("parentId").is_none() => {
                self.frame_id = params["frame"]["id"].as_str().unwrap_or_default().into();
                let loader = params["frame"]["loaderId"].as_str().unwrap_or_default();
                self.frame_loader = loader.into();
                self.navigating_to = None;
                self.document(loader);
            }
            "Network.requestWillBeSent" => {
                if params["type"] == "Document"
                    && params["frameId"].as_str() == Some(self.frame_id.as_str())
                {
                    self.document(params["loaderId"].as_str().unwrap_or_default());
                }
                let Some(id) = params["requestId"].as_str() else {
                    return;
                };
                if let Some(redirect) = params.get("redirectResponse") {
                    if let Some(previous) = self
                        .requests
                        .iter_mut()
                        .rev()
                        .find(|request| request.id == id)
                    {
                        previous.entry["status"] = redirect["status"].clone();
                        previous.entry["outcome"] = json!("complete");
                    }
                }
                if self.requests.len() == BUFFER_LIMIT {
                    self.requests.pop_front();
                    self.requests_dropped += 1;
                }
                self.requests.push_back(NetworkRequest {
                    id: id.into(),
                    entry: json!({
                        "method":bounded_text(params["request"]["method"].as_str().unwrap_or_default()),
                        "url":sanitize_url(params["request"]["url"].as_str().unwrap_or_default()),
                        "resource_type":bounded_text(params["type"].as_str().unwrap_or("other")).to_ascii_lowercase(),
                        "status":null,"outcome":"pending"
                    }),
                    status: Value::Null,
                });
            }
            "Network.responseReceived" | "Network.loadingFinished" | "Network.loadingFailed" => {
                let Some(id) = params["requestId"].as_str() else {
                    return;
                };
                let Some(request) = self
                    .requests
                    .iter_mut()
                    .rev()
                    .find(|request| request.id == id)
                else {
                    return;
                };
                match method {
                    "Network.responseReceived" => {
                        request.status = params["response"]["status"].clone()
                    }
                    "Network.loadingFinished" => {
                        request.entry["status"] = request.status.clone();
                        request.entry["outcome"] = json!("complete");
                    }
                    _ => {
                        request.entry["status"] = request.status.clone();
                        request.entry["outcome"] = json!("failed");
                    }
                }
            }
            "Runtime.consoleAPICalled" => {
                let mut message = String::new();
                if let Some(args) = params["args"].as_array() {
                    for arg in args {
                        if message.chars().count() >= TEXT_LIMIT {
                            break;
                        }
                        if !message.is_empty() {
                            message.push(' ');
                        }
                        let text = match arg.get("value") {
                            Some(Value::String(value)) => value.clone(),
                            Some(value) => value.to_string(),
                            None => arg["unserializableValue"]
                                .as_str()
                                .or_else(|| arg["description"].as_str())
                                .unwrap_or("[object]")
                                .into(),
                        };
                        message.extend(
                            text.chars()
                                .take(TEXT_LIMIT.saturating_sub(message.chars().count())),
                        );
                    }
                }
                self.message(params["type"].as_str().unwrap_or("log"), message);
            }
            "Runtime.exceptionThrown" => {
                let details = &params["exceptionDetails"];
                let text = details["exception"]["description"]
                    .as_str()
                    .or_else(|| details["text"].as_str())
                    .unwrap_or("Uncaught exception");
                self.message("error", bounded_text(text));
            }
            _ => {}
        }
    }

    fn message(&mut self, kind: &str, message: String) {
        if self.messages.len() == BUFFER_LIMIT {
            self.messages.pop_front();
            self.messages_dropped += 1;
        }
        self.messages
            .push_back(json!({"type":bounded_text(kind),"message":message}));
    }

    pub(super) fn network(&self, limit: usize) -> Value {
        let requests: Vec<_> = self
            .requests
            .iter()
            .skip(self.requests.len().saturating_sub(limit))
            .map(|request| &request.entry)
            .collect();
        json!({"success":true,"requests":requests,"dropped":self.requests_dropped,"truncated":self.requests_dropped > 0 || self.requests.len() > limit})
    }

    pub(super) fn console(&self, limit: usize) -> Value {
        let messages: Vec<_> = self
            .messages
            .iter()
            .skip(self.messages.len().saturating_sub(limit))
            .collect();
        json!({"success":true,"messages":messages,"dropped":self.messages_dropped,"truncated":self.messages_dropped > 0 || self.messages.len() > limit})
    }
}

impl super::FidelitySession {
    pub(super) async fn page_diagnostics(&mut self, request: &Value) -> Result<Value, String> {
        let limit = diagnostic_limit(request)?;
        // The frame-tree roundtrip also drains already queued CDP events without evaluating page code.
        if self.session.is_empty() {
            return Err("NO_ACTIVE_PAGE".into());
        }
        let tree = self.call("Page.getFrameTree", json!({}), true).await?;
        let url = tree["frameTree"]["frame"]["url"]
            .as_str()
            .ok_or("NO_ACTIVE_PAGE")?;
        self.policy.parse(url).map_err(|_| "NO_ACTIVE_PAGE")?;
        let diagnostics = self
            .diagnostics
            .get(&self.session)
            .ok_or("NO_ACTIVE_PAGE")?;
        Ok(if request["operation"] == "network_requests" {
            diagnostics.network(limit)
        } else {
            diagnostics.console(limit)
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn network_records_finish_fail_and_redact_urls() {
        let mut diagnostics = PageDiagnostics {
            frame_id: "main".into(),
            ..PageDiagnostics::default()
        };
        diagnostics.event("Network.requestWillBeSent", &json!({"requestId":"1","frameId":"main","loaderId":"a","type":"Document","request":{"method":"GET","url":"https://user:secret@example.com/path?token=secret#private"}}));
        diagnostics.event(
            "Network.responseReceived",
            &json!({"requestId":"1","response":{"status":200}}),
        );
        diagnostics.event("Network.loadingFinished", &json!({"requestId":"1"}));
        diagnostics.event("Network.requestWillBeSent", &json!({"requestId":"2","type":"Fetch","request":{"method":"GET","url":"https://example.com/api?q=secret"}}));
        diagnostics.event("Network.loadingFailed", &json!({"requestId":"2"}));
        let result = diagnostics.network(50);
        assert_eq!(
            result["requests"][0],
            json!({"method":"GET","url":"https://example.com/path","resource_type":"document","status":200,"outcome":"complete"})
        );
        assert_eq!(result["requests"][1]["outcome"], "failed");
        assert!(result["requests"][1]["status"].is_null());
    }

    #[test]
    fn buffers_are_bounded_and_recent_with_explicit_drops() {
        let mut diagnostics = PageDiagnostics::default();
        for id in 0..300 {
            diagnostics.event("Network.requestWillBeSent", &json!({"requestId":id.to_string(),"request":{"method":"GET","url":format!("https://example.com/{id}")}}));
            diagnostics.event(
                "Runtime.consoleAPICalled",
                &json!({"type":"info","args":[{"type":"number","value":id}]}),
            );
        }
        let network = diagnostics.network(2);
        assert_eq!(network["requests"].as_array().unwrap().len(), 2);
        assert_eq!(network["requests"][0]["url"], "https://example.com/298");
        assert_eq!(network["dropped"], 44);
        assert_eq!(network["truncated"], true);
        let console = diagnostics.console(2);
        assert_eq!(
            console["messages"][0],
            json!({"type":"info","message":"298"})
        );
        assert_eq!(console["dropped"], 44);
        assert_eq!(console["truncated"], true);
    }

    #[test]
    fn navigation_resets_only_on_new_main_document() {
        let mut diagnostics = PageDiagnostics {
            frame_id: "main".into(),
            ..PageDiagnostics::default()
        };
        diagnostics.event(
            "Runtime.consoleAPICalled",
            &json!({"type":"log","args":[{"value":"old"}]}),
        );
        diagnostics.event(
            "Page.frameNavigated",
            &json!({"frame":{"id":"child","parentId":"main","loaderId":"iframe"}}),
        );
        assert_eq!(
            diagnostics.console(50)["messages"]
                .as_array()
                .unwrap()
                .len(),
            1
        );
        diagnostics.event("Network.requestWillBeSent", &json!({"requestId":"1","frameId":"main","loaderId":"new","type":"Document","request":{"method":"GET","url":"https://example.com/next"}}));
        diagnostics.event(
            "Runtime.consoleAPICalled",
            &json!({"type":"log","args":[{"value":"new"}]}),
        );
        diagnostics.event(
            "Page.frameNavigated",
            &json!({"frame":{"id":"main","loaderId":"new"}}),
        );
        assert_eq!(diagnostics.console(50)["messages"][0]["message"], "new");
        assert_eq!(
            diagnostics.network(50)["requests"]
                .as_array()
                .unwrap()
                .len(),
            1
        );
    }

    #[test]
    fn console_and_urls_are_bounded_without_retaining_handles_or_bodies() {
        let mut diagnostics = PageDiagnostics::default();
        diagnostics.event("Runtime.consoleAPICalled", &json!({"type":"warn","args":[{"type":"string","value":"🦀".repeat(3000)},{"type":"object","objectId":"secret-handle","description":"Object"}]}));
        let result = diagnostics.console(50);
        assert_eq!(
            result["messages"][0]["message"]
                .as_str()
                .unwrap()
                .chars()
                .count(),
            2048
        );
        assert!(!result.to_string().contains("secret-handle"));
        assert_eq!(sanitize_url("data:text/plain,secret-body"), "[redacted]");
        assert_eq!(
            sanitize_url(&format!("https://example.com/{}", "x".repeat(3000)))
                .chars()
                .count(),
            2048
        );
    }

    #[test]
    fn diagnostic_limit_is_strict() {
        assert_eq!(diagnostic_limit(&json!({})).unwrap(), 50);
        for value in [
            json!(0),
            json!(101),
            json!(-1),
            json!(1.5),
            json!(true),
            json!(null),
            json!("2"),
        ] {
            assert_eq!(
                diagnostic_limit(&json!({"limit":value})).unwrap_err(),
                "INVALID_ARGUMENT"
            );
        }
        assert_eq!(diagnostic_limit(&json!({"limit":100})).unwrap(), 100);
    }
}
