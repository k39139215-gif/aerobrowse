use crate::native_browser::FidelitySession;
use rmcp::{
    model::*, service::RequestContext, transport::async_rw::AsyncRwTransport, ErrorData,
    RoleServer, ServerHandler, ServiceExt,
};
use serde_json::{json, Value};
use std::{collections::HashMap, sync::Arc, time::Duration};
use tokio::io::AsyncWriteExt;
use tokio::sync::Mutex;
use unicode_casefold::UnicodeCaseFold;

const INPUT_FRAME_LIMIT: usize = 8 * 1024 * 1024;

struct Definition {
    tool: Tool,
    validator: jsonschema::Validator,
}

struct Session {
    browser: Option<FidelitySession>,
    touched: tokio::time::Instant,
}

#[derive(Clone)]
struct NativeServer {
    definitions: Arc<Vec<Definition>>,
    sessions: Arc<Mutex<HashMap<String, Session>>>,
}

impl NativeServer {
    fn new() -> Result<Self, String> {
        let tools: Vec<Tool> = serde_json::from_str(include_str!("native_tools.json"))
            .map_err(|_| "TOOL_SCHEMA_ERROR")?;
        // Discovery, capabilities and dispatch share this registry.
        let sensitive = std::env::var("AEROBROWSE_ENABLE_SENSITIVE_TOOLS").as_deref() == Ok("1");
        let definitions = tools
            .into_iter()
            .filter(|tool| {
                sensitive
                    || !matches!(
                        tool.name.as_ref(),
                        "browser_evaluate"
                            | "browser_cookies"
                            | "browser_session_state"
                            | "browser_authorization"
                    )
            })
            .map(|tool| {
                let schema = Value::Object((*tool.input_schema).clone());
                let validator =
                    jsonschema::validator_for(&schema).map_err(|_| "TOOL_SCHEMA_ERROR")?;
                Ok(Definition { tool, validator })
            })
            .collect::<Result<Vec<_>, String>>()?;
        Ok(Self {
            definitions: Arc::new(definitions),
            sessions: Arc::new(Mutex::new(HashMap::new())),
        })
    }

    async fn close_all(&self) {
        let sessions = std::mem::take(&mut *self.sessions.lock().await);
        for (_, session) in sessions {
            if let Some(browser) = session.browser {
                let _ = browser.close().await;
            }
        }
    }

    async fn expire_idle(&self) {
        let mut sessions = self.sessions.lock().await;
        let expired = sessions
            .iter()
            .filter(|(_, session)| session.touched.elapsed() > Duration::from_secs(300))
            .map(|(id, _)| id.clone())
            .collect::<Vec<_>>();
        for id in expired {
            if let Some(session) = sessions.remove(&id) {
                if let Some(browser) = session.browser {
                    let _ = browser.close().await;
                }
            }
        }
    }
    async fn pump_browser(&self) {
        let mut sessions = self.sessions.lock().await;
        for session in sessions.values_mut() {
            if let Some(browser) = session.browser.as_mut() {
                if browser.pump().await.is_err() {
                    if let Some(browser) = session.browser.take() {
                        let _ = browser.close().await;
                    }
                }
            }
        }
    }

    async fn execute(
        &self,
        name: &str,
        args: Value,
        context: &RequestContext<RoleServer>,
    ) -> Value {
        if name == "browser_capabilities" {
            return json!({"success":true,"engine":"native_fidelity","input_mode":"synthetic_dom","max_sessions":1,"max_tabs":8,"transfer_file_limit_bytes":16777216,"transfer_chunk_limit_bytes":262144,"operations":self.definitions.iter().map(|d|d.tool.name.as_ref()).collect::<Vec<_>>()});
        }
        let mut sessions = self.sessions.lock().await;
        let id = match args["session_id"].as_str() {
            Some(id) => id.to_string(),
            None if name == "browser_navigate" => {
                if !sessions.is_empty() {
                    return failure("SESSION_RESOURCE_LIMIT");
                }
                let id = uuid::Uuid::new_v4().simple().to_string();
                sessions.insert(
                    id.clone(),
                    Session {
                        browser: None,
                        touched: tokio::time::Instant::now(),
                    },
                );
                id
            }
            _ => return failure("SESSION_NOT_FOUND"),
        };
        if name == "browser_close" {
            return match sessions.remove(&id) {
                None => failure("SESSION_NOT_FOUND"),
                Some(session) => match session.browser {
                    None => json!({"success":true,"session_id":id}),
                    Some(browser) => match browser.close().await {
                        Ok(()) => json!({"success":true,"session_id":id}),
                        Err(code) => failure(&code),
                    },
                },
            };
        }
        let Some(session) = sessions.get_mut(&id) else {
            return failure("SESSION_NOT_FOUND");
        };
        session.touched = tokio::time::Instant::now();
        if session.browser.is_none() {
            if name != "browser_navigate" {
                return failure("NO_ACTIVE_PAGE");
            }
            let launched = tokio::select! {
                _=context.ct.cancelled()=>Err("REQUEST_CANCELLED".into()),
                result=FidelitySession::launch()=>result,
            };
            match launched {
                Ok(browser) => session.browser = Some(browser),
                Err(code) => {
                    sessions.remove(&id);
                    return failure(&code);
                }
            }
        }
        let mut request = args.clone();
        let operation = name.strip_prefix("browser_").unwrap_or(name);
        request["operation"] = json!(operation);
        if operation == "check" {
            request["value"] = args["checked"].clone();
        }
        if operation == "press" {
            request["value"] = args["key"].clone();
        }
        if operation == "wait" {
            if let Some(object) = request.as_object_mut() {
                object.retain(|key, value| {
                    !["name", "role", "action_id", "generation"].contains(&key.as_str())
                        || !value.is_null()
                });
            }
        }
        let browser = session.browser.as_mut().expect("browser initialized");
        let result = if operation == "find_text" {
            browser
                .retained_markdown()
                .map(|text| find_text(text, &args))
        } else {
            tokio::select! {
                _=context.ct.cancelled()=>Err("REQUEST_CANCELLED".into()),
                result=browser.bounded(&request)=>result,
            }
        };
        let mut result = match result {
            Ok(value) => value,
            Err(code) => {
                if code == "REQUEST_CANCELLED" {
                    if let Some(browser) = session.browser.take() {
                        let _ = browser.close().await;
                    }
                }
                failure(&code)
            }
        };
        result["session_id"] = json!(id);
        result["request_id"] = json!(context.id.to_string());
        result
    }
}

impl ServerHandler for NativeServer {
    fn get_info(&self) -> ServerConfig {
        ServerConfig::new(ServerCapabilities::builder().enable_tools().build())
            .with_instructions("Navigate to create an owned native browser session. Reuse session_id and refresh action IDs after page changes. Browser execution requires Linux namespaces and delegated cgroups.")
    }

    async fn list_tools(
        &self,
        _request: Option<PaginatedRequestParams>,
        _context: RequestContext<RoleServer>,
    ) -> Result<ListToolsResult, ErrorData> {
        Ok(ListToolsResult {
            tools: self.definitions.iter().map(|d| d.tool.clone()).collect(),
            ..Default::default()
        })
    }

    async fn call_tool(
        &self,
        request: CallToolRequestParams,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResponse, ErrorData> {
        let Some(definition) = self
            .definitions
            .iter()
            .find(|d| d.tool.name == request.name)
        else {
            return Ok(CallToolResult::structured_error(failure("UNKNOWN_TOOL")).into());
        };
        let args = Value::Object(request.arguments.unwrap_or_default());
        if !definition.validator.is_valid(&args) {
            return Ok(CallToolResult::structured_error(failure("INVALID_ARGUMENT")).into());
        }
        let result = self.execute(&request.name, args, &context).await;
        if result.to_string().len() > 4 * 1024 * 1024 {
            return Ok(CallToolResult::structured_error(failure("RESPONSE_TOO_LARGE")).into());
        }
        Ok(if result["success"].as_bool() == Some(false) {
            CallToolResult::structured_error(result)
        } else {
            CallToolResult::structured(result)
        }
        .into())
    }
}

fn failure(code: &str) -> Value {
    json!({"success":false,"error":{"code":code,"message":"Operation failed"}})
}

fn find_text(text: &str, args: &Value) -> Value {
    let query = args["query"].as_str().unwrap_or_default();
    let sensitive = args["case_sensitive"].as_bool().unwrap_or(false);
    let limit = args["max_results"].as_u64().unwrap_or(5) as usize;
    let mut haystack = String::new();
    let mut offsets = Vec::new();
    for (offset, ch) in text.chars().enumerate() {
        let folded = if sensitive { ch.to_string() } else { fold(ch) };
        for _ in 0..folded.len() {
            offsets.push(offset);
        }
        haystack.push_str(&folded);
    }
    let needle = if sensitive {
        query.to_string()
    } else {
        query.chars().map(fold).collect::<String>()
    };
    let characters = text.chars().collect::<Vec<_>>();
    let mut matches = Vec::new();
    let mut truncated = false;
    let mut cursor = 0;
    while let Some(relative) = haystack[cursor..].find(&needle) {
        let start = cursor + relative;
        let end = start + needle.len();
        if needle.is_empty() {
            break;
        }
        let whole_start = start == 0 || offsets[start] != offsets[start - 1];
        let whole_end = end == offsets.len() || offsets[end - 1] != offsets[end];
        if whole_start && whole_end {
            if matches.len() == limit {
                truncated = true;
                break;
            }
            let position = offsets[start];
            let stop = (offsets[end - 1] + 81).min(characters.len());
            let snippet = characters[position.saturating_sub(80)..stop]
                .iter()
                .collect::<String>();
            matches.push(json!({"position":position,"snippet":snippet}));
            cursor = end;
        } else {
            // A rejected partial fold may overlap a complete match (ss in sß).
            cursor = start + haystack[start..].chars().next().unwrap().len_utf8();
        }
    }
    json!({"success":true,"query":query,"case_sensitive":sensitive,"matches":matches,"truncated":truncated})
}

fn fold(ch: char) -> String {
    std::iter::once(ch).case_fold().collect()
}

pub async fn run() -> Result<(), String> {
    let server = NativeServer::new()?;
    let (input, mut forwarded) = tokio::io::duplex(INPUT_FRAME_LIMIT);
    let (chunks, mut incoming) = tokio::sync::mpsc::channel::<Vec<u8>>(1);
    // Tokio stdin uses blocking work that cannot be aborted at a frame deadline.
    // The detached reader queues one chunk outside the bounded frame.
    std::thread::spawn(move || {
        use std::io::Read;
        let mut stdin = std::io::stdin().lock();
        loop {
            let mut buffer = vec![0_u8; 4096];
            let Ok(count) = stdin.read(&mut buffer) else {
                break;
            };
            if count == 0 {
                break;
            }
            buffer.truncate(count);
            if chunks.blocking_send(buffer).is_err() {
                break;
            }
        }
    });
    let mut ingress = tokio::spawn(async move {
        let mut frame = Vec::new();
        let mut deadline = None;
        loop {
            let chunk = match deadline {
                Some(limit) => tokio::time::timeout_at(limit, incoming.recv())
                    .await
                    .map_err(|_| "INPUT_TIMEOUT")?,
                None => incoming.recv().await,
            };
            let Some(chunk) = chunk else {
                return if frame.is_empty() {
                    Ok(())
                } else {
                    Err("INPUT_CLOSED")
                };
            };
            for byte in chunk {
                if frame.is_empty() {
                    deadline = Some(tokio::time::Instant::now() + Duration::from_secs(10));
                }
                frame.push(byte);
                if frame.len() > INPUT_FRAME_LIMIT {
                    return Err("REQUEST_TOO_LARGE");
                }
                if byte == b'\n' {
                    forwarded
                        .write_all(&frame)
                        .await
                        .map_err(|_| "INPUT_CLOSED")?;
                    frame.clear();
                    deadline = None;
                }
            }
        }
    });
    let transport = AsyncRwTransport::new_server(input, tokio::io::stdout())
        .with_max_line_length(INPUT_FRAME_LIMIT);
    let service = server
        .clone()
        .serve(transport)
        .await
        .map_err(|_| "MCP_INITIALIZATION_FAILED")?;
    let mut waiting = std::pin::pin!(service.waiting());
    let mut sweep = tokio::time::interval(Duration::from_secs(30));
    let mut browser_events = tokio::time::interval(Duration::from_millis(10));
    browser_events.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
    let result = loop {
        tokio::select! {
            result=&mut waiting=>break result.map(|_| ()).map_err(|_|"MCP_RUNTIME_FAILED"),
            result=&mut ingress=>{
                let ingress_result=result.map_err(|_| "INPUT_CLOSED").and_then(|value| value);
                let _ = (&mut waiting).await;
                break ingress_result;
            },
            _=sweep.tick()=>server.expire_idle().await,
            _=browser_events.tick()=>server.pump_browser().await,
        }
    };
    ingress.abort();
    server.close_all().await;
    result.map(|_| ()).map_err(str::to_string)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn search_preserves_unicode_offsets_and_complete_characters() {
        let cases: Vec<Value> =
            serde_json::from_str(include_str!("../../tests/vectors/find_text.json")).unwrap();
        for case in cases {
            let result = find_text(case["text"].as_str().unwrap(), &case);
            let positions: Vec<_> = result["matches"]
                .as_array()
                .unwrap()
                .iter()
                .map(|m| &m["position"])
                .collect();
            assert_eq!(json!(positions), case["positions"], "{case}");
            assert_eq!(result["truncated"], case["truncated"], "{case}");
        }
    }
}
