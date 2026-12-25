mod pruner;
mod security;
mod tokenizer;
mod turbo;

use ipnet::IpNet;
use serde_json::json;
use std::collections::HashMap;

pub struct TurboSession {
    engine: turbo::TurboEngine,
}

impl TurboSession {
    pub fn new(allow_networks: Vec<String>) -> Result<Self, String> {
        let allowed = allow_networks
            .into_iter()
            .map(|value| {
                value
                    .parse::<IpNet>()
                    .map_err(|_| "INVALID_RUNTIME_CONFIG".to_string())
            })
            .collect::<Result<Vec<_>, _>>()?;
        Ok(Self {
            engine: turbo::TurboEngine::with_allowlist(allowed),
        })
    }

    pub async fn fetch_json(
        &self,
        url: &str,
        headers: Option<&HashMap<String, String>>,
    ) -> Result<String, String> {
        let envelope = match self.engine.fetch_with_headers(url, headers).await {
            Ok(result) => json!({"success": true, "result": result}),
            Err(code) => json!({
                "success": false,
                "error": {"code": code, "message": "Operation failed"}
            }),
        };
        serde_json::to_string(&envelope).map_err(|_| "SERIALIZATION_ERROR".to_string())
    }
}
