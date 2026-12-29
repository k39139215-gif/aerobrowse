//! Bounded socket relay. Only the host broker opens validated, pinned sockets.
use super::*;
use futures_util::{SinkExt, StreamExt};
use tokio::sync::mpsc;
use tokio::task::{AbortHandle, JoinSet};
use tokio_tungstenite::tungstenite::{
    client::IntoClientRequest, protocol::WebSocketConfig, Message,
};

pub(super) const BINDING: &str = "__aeroSocketBinding";
pub(super) const RUNTIME: &str = include_str!("../../aerobrowse/websocket_runtime.js");
const MESSAGE_LIMIT: usize = 256 * 1024;
const TOTAL_LIMIT: usize = 8 * 1024 * 1024;

#[derive(Clone, Debug, Eq, Hash, PartialEq)]
pub(super) struct Key {
    pub session: String,
    pub context: u64,
    pub id: String,
}

pub(super) struct Event {
    pub key: Key,
    pub value: Value,
}

struct Connection {
    outgoing: mpsc::Sender<Message>,
    abort: AbortHandle,
}

pub(super) struct Broker {
    connections: HashMap<Key, Connection>,
    jobs: JoinSet<()>,
    events: mpsc::Sender<Event>,
    pub incoming: mpsc::Receiver<Event>,
}

impl Broker {
    #[cfg(target_os = "linux")]
    pub fn new() -> Self {
        let (events, incoming) = mpsc::channel(4);
        Self {
            connections: HashMap::new(),
            jobs: JoinSet::new(),
            events,
            incoming,
        }
    }

    pub fn capacity(&self) -> usize {
        self.connections.len()
    }

    pub fn start(
        &mut self,
        key: Key,
        policy: std::sync::Arc<NetworkPolicy>,
        request: Value,
    ) -> bool {
        while self.jobs.try_join_next().is_some() {}
        if self.connections.len() >= 8 || self.connections.contains_key(&key) {
            return false;
        }
        let (outgoing, queue) = mpsc::channel(4);
        let events = self.events.clone();
        let task_key = key.clone();
        let abort = self.jobs.spawn(async move {
            let _ = tokio::time::timeout(
                Duration::from_secs(300),
                relay(&task_key, policy, request, queue, &events),
            )
            .await;
            let _ = events
                .send(Event {
                    key: task_key,
                    value: json!({"type":"closed"}),
                })
                .await;
        });
        self.connections.insert(key, Connection { outgoing, abort });
        true
    }
    pub fn message(&mut self, key: &Key, payload: &Value) -> bool {
        let result = decode_message(payload).and_then(|message| {
            self.connections
                .get(key)
                .ok_or("SOCKET_CLOSED")?
                .outgoing
                .try_send(message)
                .map_err(|_| "SOCKET_CAPACITY")
        });
        if result.is_err() {
            self.remove(key);
        }
        result.is_ok()
    }

    pub fn remove(&mut self, key: &Key) {
        if let Some(connection) = self.connections.remove(key) {
            connection.abort.abort();
        }
    }

    pub fn clear_context(&mut self, session: &str, context: Option<u64>) {
        self.connections.retain(|key, connection| {
            let remove = key.session == session && context.is_none_or(|id| key.context == id);
            if remove {
                connection.abort.abort();
            }
            !remove
        });
    }
}

fn decode_message(payload: &Value) -> Result<Message, &'static str> {
    let data = payload["data"].as_str().ok_or("INVALID_MESSAGE")?;
    if data.len() > MESSAGE_LIMIT * 2 {
        return Err("MESSAGE_LIMIT");
    }
    if payload["binary"].as_bool() == Some(true) {
        let bytes = STANDARD.decode(data).map_err(|_| "INVALID_MESSAGE")?;
        if bytes.len() > MESSAGE_LIMIT {
            return Err("MESSAGE_LIMIT");
        }
        Ok(Message::Binary(bytes.into()))
    } else {
        if data.len() > MESSAGE_LIMIT {
            return Err("MESSAGE_LIMIT");
        }
        Ok(Message::Text(data.to_owned().into()))
    }
}

async fn relay(
    key: &Key,
    policy: std::sync::Arc<NetworkPolicy>,
    request: Value,
    mut outgoing: mpsc::Receiver<Message>,
    events: &mpsc::Sender<Event>,
) -> Result<(), String> {
    let raw = request["url"].as_str().ok_or("INVALID_URL")?;
    let (url, addresses) = policy
        .socket_destination(raw, request["origin"].as_str().ok_or("INVALID_ORIGIN")?)
        .await?;
    let protocols = request["protocols"].as_array().ok_or("INVALID_PROTOCOL")?;
    if protocols.len() > 16 {
        return Err("INVALID_PROTOCOL".into());
    }
    let protocols = protocols
        .iter()
        .map(|p| p.as_str().ok_or("INVALID_PROTOCOL"))
        .collect::<Result<Vec<_>, _>>()?;
    if protocols.iter().any(|p| {
        p.is_empty()
            || p.len() > 128
            || !p
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"!#$%&'*+-.^_`|~".contains(&b))
    }) {
        return Err("INVALID_PROTOCOL".into());
    }
    let mut handshake = raw.into_client_request().map_err(|_| "INVALID_URL")?;
    for (name, value) in [
        ("Origin", request["origin"].as_str().unwrap_or_default()),
        ("Cookie", request["cookies"].as_str().unwrap_or_default()),
    ] {
        if value.len() > 32768 {
            return Err("INVALID_HEADER".into());
        }
        handshake
            .headers_mut()
            .insert(name, value.parse().map_err(|_| "INVALID_HEADER")?);
    }
    if let Some(value) = policy.socket_authorization(&url)? {
        handshake.headers_mut().insert(
            "Authorization",
            value.parse().map_err(|_| "INVALID_HEADER")?,
        );
    }
    if !protocols.is_empty() {
        handshake.headers_mut().insert(
            "Sec-WebSocket-Protocol",
            protocols
                .join(", ")
                .parse()
                .map_err(|_| "INVALID_PROTOCOL")?,
        );
    }
    let config = WebSocketConfig::default()
        .max_message_size(Some(MESSAGE_LIMIT))
        .max_frame_size(Some(MESSAGE_LIMIT));
    let (mut socket, response) = tokio::time::timeout(Duration::from_secs(5), async {
        let stream = tokio::net::TcpStream::connect(addresses.as_slice())
            .await
            .map_err(|_| "SOCKET_CONNECT_FAILED")?;
        tokio_tungstenite::client_async_tls_with_config(handshake, stream, Some(config), None)
            .await
            .map_err(|_| "SOCKET_HANDSHAKE_FAILED")
    })
    .await
    .map_err(|_| "SOCKET_TIMEOUT")??;
    let selected = response
        .headers()
        .get("Sec-WebSocket-Protocol")
        .map(|p| p.to_str())
        .transpose()
        .map_err(|_| "INVALID_PROTOCOL")?
        .unwrap_or("");
    if (!protocols.is_empty() && !protocols.contains(&selected))
        || (protocols.is_empty() && !selected.is_empty())
    {
        return Err("INVALID_PROTOCOL".into());
    }
    events
        .send(Event {
            key: key.clone(),
            value: json!({"type":"open","protocol":selected}),
        })
        .await
        .map_err(|_| "SOCKET_CLOSED")?;
    let mut sent = 0_usize;
    let mut received = 0_usize;
    loop {
        tokio::select! {
            message = outgoing.recv() => {
                let Some(message) = message else { break; };
                sent += message.len();
                if sent > TOTAL_LIMIT { break; }
                socket.send(message).await.map_err(|_| "SOCKET_WRITE_FAILED")?;
            }
            message = socket.next() => {
                let Some(Ok(message)) = message else { break; };
                received += message.len();
                if received > TOTAL_LIMIT { break; }
                let value = match message {
                    Message::Text(value) => json!({"type":"message","data":value.as_str(),"binary":false}),
                    Message::Binary(value) => json!({"type":"message","data":STANDARD.encode(value),"binary":true}),
                    Message::Ping(_) => { socket.flush().await.map_err(|_| "SOCKET_WRITE_FAILED")?; continue; }
                    Message::Close(_) => break,
                    _ => continue,
                };
                events.send(Event { key:key.clone(), value }).await.map_err(|_| "SOCKET_CLOSED")?;
            }
        }
    }
    let _ = tokio::time::timeout(Duration::from_secs(1), socket.close(None)).await;
    Ok(())
}

impl FidelitySession {
    pub(crate) async fn pump(&mut self) -> Result<(), String> {
        if let Ok(activity) =
            tokio::time::timeout(Duration::from_millis(5), self.next_activity()).await
        {
            self.apply_activity(activity?).await?;
        }
        Ok(())
    }

    pub(super) async fn socket_binding(&mut self, event: &Value) -> Result<(), String> {
        let session = event["sessionId"].as_str().ok_or("CDP_PROTOCOL_ERROR")?;
        let context = event["params"]["executionContextId"]
            .as_u64()
            .ok_or("CDP_PROTOCOL_ERROR")?;
        let Some((origin, frame_id)) = self
            .socket_contexts
            .get(&(session.to_string(), context))
            .cloned()
        else {
            return Ok(());
        };
        let Some(raw) = event["params"]["payload"]
            .as_str()
            .filter(|p| p.len() <= MESSAGE_LIMIT * 2 + 16384)
        else {
            return Ok(());
        };
        let Ok(mut payload) = serde_json::from_str::<Value>(raw) else {
            return Ok(());
        };
        if payload["token"].as_str() != Some(self.socket_token.as_str()) {
            return Ok(());
        }
        let Some(id) = payload["id"]
            .as_str()
            .filter(|id| !id.is_empty() && id.len() <= 32)
        else {
            return Ok(());
        };
        let key = Key {
            session: session.to_string(),
            context,
            id: id.to_string(),
        };
        if !self
            .diagnostics
            .get(session)
            .is_some_and(|page| page.frame_id == frame_id)
        {
            return self
                .socket_event(Event {
                    key,
                    value: json!({"type":"closed"}),
                })
                .await;
        }
        match payload["type"].as_str() {
            Some("connect") => {
                let Some(raw) = payload["url"].as_str() else {
                    return self
                        .socket_event(Event {
                            key,
                            value: json!({"type":"closed"}),
                        })
                        .await;
                };
                let Ok(target) = self.policy.socket_url(raw, &origin) else {
                    return self
                        .socket_event(Event {
                            key,
                            value: json!({"type":"closed"}),
                        })
                        .await;
                };
                payload["origin"] = json!(origin);
                if self.socket_handshakes.len() + self.sockets.capacity() >= 8
                    || self.pending_sockets.len() >= MAX_PENDING_BACKGROUND
                {
                    return self
                        .socket_event(Event {
                            key,
                            value: json!({"type":"closed"}),
                        })
                        .await;
                }
                let id = self
                    .send_to(
                        "Network.getCookies",
                        json!({"urls":[target.as_str()]}),
                        Some(session),
                    )
                    .await?;
                self.socket_handshakes.insert(id, (key, payload));
            }
            Some("message") => {
                if !self.sockets.message(&key, &payload) {
                    return self
                        .socket_event(Event {
                            key,
                            value: json!({"type":"closed"}),
                        })
                        .await;
                }
            }
            Some("close") => {
                self.sockets.remove(&key);
                let pending = self
                    .socket_handshakes
                    .iter()
                    .filter(|(_, (pending_key, _))| pending_key == &key)
                    .map(|(id, _)| *id)
                    .collect::<Vec<_>>();
                for id in pending {
                    self.socket_handshakes.remove(&id);
                    self.pending_sockets.insert(id);
                }
            }
            _ => {}
        }
        Ok(())
    }

    pub(super) async fn socket_event(&mut self, event: Event) -> Result<(), String> {
        if event.value["type"] == "closed" {
            self.sockets.remove(&event.key);
        }
        if !self
            .socket_contexts
            .contains_key(&(event.key.session.clone(), event.key.context))
        {
            return Ok(());
        }
        let mut value = event.value;
        value["id"] = json!(event.key.id);
        if self.pending_background.len() + self.pending_sockets.len() >= MAX_PENDING_BACKGROUND {
            return Err("CDP_CAPACITY_EXCEEDED".into());
        }
        let id = self.send_to("Runtime.evaluate", json!({
            "expression":format!("globalThis.__aeroSocketDispatch&&globalThis.__aeroSocketDispatch({value})"),
            "contextId":event.key.context,"returnByValue":true
        }), Some(&event.key.session)).await?;
        self.pending_sockets.insert(id);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn socket_messages_enforce_decoded_byte_limits() {
        assert!(decode_message(&json!({"data":"x".repeat(MESSAGE_LIMIT),"binary":false})).is_ok());
        assert!(
            decode_message(&json!({"data":"é".repeat(MESSAGE_LIMIT / 2 + 1),"binary":false}))
                .is_err()
        );
        assert!(decode_message(
            &json!({"data":STANDARD.encode(vec![0; MESSAGE_LIMIT]),"binary":true})
        )
        .is_ok());
        assert!(decode_message(
            &json!({"data":STANDARD.encode(vec![0; MESSAGE_LIMIT + 1]),"binary":true})
        )
        .is_err());
        assert!(decode_message(&json!({"data":"!invalid!","binary":true})).is_err());
    }
}
