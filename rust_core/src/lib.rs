mod pruner;
mod security;
mod tokenizer;
mod turbo;

// The binary shares the library's implementation and process-local tokenizer.
#[doc(hidden)]
pub mod cli {
    pub use crate::pruner::SemanticPruner;
    pub use crate::tokenizer::prewarm;
    #[cfg(all(feature = "native-js", target_os = "linux"))]
    pub use crate::turbo::native_js::run_worker;
    pub use crate::turbo::{run_stdio_session, TurboEngine};

    pub mod security {
        pub use crate::security::{parse_url, public_ip, DEADLINE, MAX_BYTES};
    }
}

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
            engine: turbo::TurboEngine::for_python(allowed),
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
