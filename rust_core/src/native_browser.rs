//! Native CDP pipe transport with correlation, bounded frames and an isolated process.
use crate::native_network::NetworkPolicy;
use crate::security::MAX_BYTES;
use aerobrowse::cli::SemanticPruner;
use base64::{engine::general_purpose::STANDARD, Engine};
use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};
use std::io::Write as StdWrite;
#[cfg(target_os = "linux")]
use std::process::Stdio;
use std::sync::mpsc::{self, SyncSender};
use std::thread::{self, JoinHandle};
use std::time::Duration;
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
#[cfg(target_os = "linux")]
use tokio::process::Command;
use tokio::process::{Child, ChildStdin, ChildStdout};

// Fetch events include both JSON-escaped postData and base64 postDataEntries.
const FRAME_LIMIT: usize = 96 * 1024 * 1024;
const INPUT_FRAME_LIMIT: usize = 8 * 1024 * 1024;
const MAX_PENDING_BACKGROUND: usize = 512;
const MAX_NETWORK_BROKER_JOBS: usize = 512;
const OPERATION_TIMEOUT: Duration = Duration::from_secs(30);
const ACTION_RUNTIME: &str = include_str!("../../aerobrowse/action_runtime.js");
const OUTPUT_THREAD_NAME: &str = "aero-native-output";

struct BrokerResult {
    session_id: String,
    request_id: String,
    main_frame: bool,
    subresource: Option<Subresource>,
    result: Result<Value, String>,
}

struct Subresource {
    session: String,
    loader: String,
}

impl Subresource {
    fn paused(session: &str, params: &Value, page: &diagnostics::PageDiagnostics) -> Option<Self> {
        if params["resourceType"].as_str()? == "Document"
            || params["frameId"].as_str()? != page.frame_id
            || page.frame_loader.is_empty()
        {
            return None;
        }
        Some(Self {
            session: session.into(),
            loader: page.frame_loader.clone(),
        })
    }

    fn retired(
        &self,
        frame: &Value,
        pages: &HashMap<String, diagnostics::PageDiagnostics>,
    ) -> bool {
        // Chromium can discard a paused interception as its owning document goes
        // away, without a Network.loadingFailed event. Never retry on the network.
        frame["sessionId"] == self.session
            && frame["error"]["code"] == -32602
            && frame["error"]["message"] == "Invalid InterceptionId."
            && pages.get(&self.session).is_some_and(|page| {
                let loader = page.navigating_to.as_ref().unwrap_or(&page.frame_loader);
                !loader.is_empty() && *loader != self.loader
            })
    }
}

struct OutputMessage {
    bytes: Vec<u8>,
    result: tokio::sync::oneshot::Sender<Result<(), String>>,
}

struct NativeOutput {
    sender: Option<SyncSender<OutputMessage>>,
    join: Option<JoinHandle<()>>,
}

impl NativeOutput {
    fn new() -> Result<Self, String> {
        let (sender, receiver) = mpsc::sync_channel::<OutputMessage>(1);
        let join = thread::Builder::new()
            .name(OUTPUT_THREAD_NAME.into())
            .spawn(move || {
                let stdout = std::io::stdout();
                let mut stdout = stdout.lock();
                while let Ok(message) = receiver.recv() {
                    let result = stdout
                        .write_all(&message.bytes)
                        .and_then(|()| stdout.flush())
                        .map_err(|error| error.to_string());
                    let failed = result.is_err();
                    let _ = message.result.send(result);
                    if failed {
                        break;
                    }
                }
            })
            .map_err(|_| "OUTPUT_THREAD_UNAVAILABLE")?;
        Ok(Self {
            sender: Some(sender),
            join: Some(join),
        })
    }

    async fn write(&self, bytes: &[u8]) -> Result<(), String> {
        let (result, received) = tokio::sync::oneshot::channel();
        self.sender
            .as_ref()
            .ok_or("OUTPUT_CLOSED")?
            .send(OutputMessage {
                bytes: bytes.to_vec(),
                result,
            })
            .map_err(|_| "OUTPUT_CLOSED")?;
        received.await.map_err(|_| "OUTPUT_CLOSED")??;
        Ok(())
    }
}

impl Drop for NativeOutput {
    fn drop(&mut self) {
        self.sender.take();
        if let Some(join) = self.join.take() {
            let _ = join.join();
        }
    }
}

enum BrowserActivity {
    Frame(Value),
    Socket(websocket::Event),
    Http(BrokerResult),
}

#[path = "native_page_tools.rs"]
mod page_tools;

#[path = "native_diagnostics.rs"]
mod diagnostics;

#[path = "native_portable.rs"]
mod portable;

#[path = "native_websocket.rs"]
mod websocket;

pub struct FidelitySession {
    child: Child,
    input: ChildStdin,
    output: BufReader<ChildStdout>,
    #[cfg(target_os = "linux")]
    resources: LinuxResources,
    policy: std::sync::Arc<NetworkPolicy>,
    broker_jobs: tokio::task::JoinSet<BrokerResult>,
    sockets: websocket::Broker,
    socket_contexts: HashMap<(String, u64), (String, String)>,
    socket_handshakes: HashMap<u64, (websocket::Key, Value)>,
    read_buffer: Vec<u8>,
    next_id: u64,
    pending_background: HashMap<u64, Option<Subresource>>,
    pending_sockets: HashSet<u64>,
    socket_token: String,
    session: String,
    browser_context: String,
    active_target: String,
    main_frame: String,
    tabs: HashMap<String, String>,
    diagnostics: HashMap<String, diagnostics::PageDiagnostics>,
    context: Option<u64>,
    generation: String,
    retained_markdown: Option<String>,
    serial: u64,
    nonce: String,
    network_error: Option<String>,
    redirect_count: usize,
    loaded: bool,
    poisoned: bool,
    compact_output: bool,
}

#[cfg(target_os = "linux")]
struct LinuxResources {
    path: std::path::PathBuf,
    guardian: Option<std::process::Child>,
    lease: Option<std::process::ChildStdin>,
}
#[cfg(target_os = "linux")]
impl LinuxResources {
    fn create() -> Result<Self, String> {
        use std::fs;
        use std::time::{SystemTime, UNIX_EPOCH};
        let root =
            std::env::var_os("AEROBROWSE_CGROUP_ROOT").ok_or("RESOURCE_ISOLATION_UNAVAILABLE")?;
        let root = std::path::PathBuf::from(root)
            .canonicalize()
            .map_err(|_| "RESOURCE_ISOLATION_UNAVAILABLE")?;
        if !root.starts_with("/sys/fs/cgroup") {
            return Err("RESOURCE_ISOLATION_UNAVAILABLE".into());
        }
        let serial = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|_| "RUNTIME_CLOCK_ERROR")?
            .as_nanos();
        let path = root.join(format!("aero-native-{}-{serial}", std::process::id()));
        fs::create_dir(&path).map_err(|_| "RESOURCE_ISOLATION_UNAVAILABLE")?;
        let mut resources = Self {
            path,
            guardian: None,
            lease: None,
        };
        let cpu = std::env::var("AEROBROWSE_NATIVE_CPU_PERCENT").unwrap_or_else(|_| "100".into());
        let cpu: u64 = cpu.parse().map_err(|_| "INVALID_RUNTIME_CONFIG")?;
        if !(1..=200).contains(&cpu) {
            return Err("INVALID_RUNTIME_CONFIG".into());
        }
        let quota = format!("{} 100000", cpu * 1000);
        for (key, value) in [
            ("memory.max", "1073741824"),
            ("memory.swap.max", "0"),
            ("pids.max", "256"),
            ("cpu.max", quota.as_str()),
        ] {
            fs::write(resources.path.join(key), value)
                .map_err(|_| "RESOURCE_ISOLATION_UNAVAILABLE")?;
        }
        let mut guardian = std::process::Command::new(
            std::env::current_exe().map_err(|_| "GUARDIAN_UNAVAILABLE")?,
        )
        .arg("native-guardian")
        .arg(&resources.path)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "GUARDIAN_UNAVAILABLE")?;
        resources.lease = guardian.stdin.take();
        resources.guardian = Some(guardian);
        Ok(resources)
    }
    fn attach(&self, pid: u32) -> Result<(), String> {
        std::fs::write(self.path.join("cgroup.procs"), pid.to_string())
            .map_err(|_| "RESOURCE_ISOLATION_UNAVAILABLE".into())
    }
    fn healthy(&self) -> Result<(), String> {
        for name in ["pids.events", "memory.events"] {
            let text = std::fs::read_to_string(self.path.join(name))
                .map_err(|_| "RESOURCE_ISOLATION_UNAVAILABLE")?;
            for line in text.lines() {
                if let Some((key, value)) = line.split_once(' ') {
                    if ["max", "oom", "oom_kill"].contains(&key) && value != "0" {
                        return Err("WORKER_RESOURCE_LIMIT".into());
                    }
                }
            }
        }
        Ok(())
    }
}
#[cfg(target_os = "linux")]
impl Drop for LinuxResources {
    fn drop(&mut self) {
        self.lease.take();
        if let Some(mut guardian) = self.guardian.take() {
            if guardian.wait().is_err() {
                eprintln!("native_cleanup outcome=error code=GUARDIAN_WAIT_FAILED");
            }
        } else if std::fs::remove_dir(&self.path).is_err() {
            eprintln!("native_cleanup outcome=error code=CGROUP_CLEANUP_FAILED");
        }
    }
}

pub fn guardian(path: std::path::PathBuf) -> Result<(), String> {
    #[cfg(not(target_os = "linux"))]
    {
        let _ = path;
        Err("NETWORK_ISOLATION_UNAVAILABLE".into())
    }
    #[cfg(target_os = "linux")]
    {
        use std::io::Read;
        let root =
            std::env::var_os("AEROBROWSE_CGROUP_ROOT").ok_or("RESOURCE_ISOLATION_UNAVAILABLE")?;
        let root = std::path::PathBuf::from(root)
            .canonicalize()
            .map_err(|_| "RESOURCE_ISOLATION_UNAVAILABLE")?;
        let checked = path
            .canonicalize()
            .map_err(|_| "RESOURCE_ISOLATION_UNAVAILABLE")?;
        if checked.parent() != Some(root.as_path())
            || !checked
                .file_name()
                .and_then(|s| s.to_str())
                .is_some_and(|s| s.starts_with("aero-native-"))
            || !root.starts_with("/sys/fs/cgroup")
        {
            return Err("INVALID_RUNTIME_CONFIG".into());
        }
        let mut byte = [0];
        loop {
            match std::io::stdin().read(&mut byte) {
                Ok(0) => break,
                Ok(_) => {}
                Err(error) if error.kind() == std::io::ErrorKind::Interrupted => continue,
                Err(_) => break,
            }
        }
        std::fs::write(checked.join("cgroup.kill"), "1").map_err(|_| "CGROUP_KILL_FAILED")?;
        for _ in 0..500 {
            match std::fs::remove_dir(&checked) {
                Ok(()) => return Ok(()),
                Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(()),
                Err(_) => std::thread::sleep(Duration::from_millis(10)),
            }
        }
        Err("CGROUP_CLEANUP_FAILED".into())
    }
}

impl FidelitySession {
    #[cfg(not(target_os = "linux"))]
    pub async fn launch() -> Result<Self, String> {
        Err("NETWORK_ISOLATION_UNAVAILABLE".into())
    }

    #[cfg(target_os = "linux")]
    pub async fn launch() -> Result<Self, String> {
        aerobrowse::cli::prewarm();
        let browser =
            std::env::var_os("AEROBROWSE_CHROMIUM").ok_or("NETWORK_ISOLATION_UNAVAILABLE")?;
        let browser = tokio::fs::canonicalize(std::path::PathBuf::from(browser))
            .await
            .map_err(|_| "NETWORK_ISOLATION_UNAVAILABLE")?;
        if !tokio::fs::metadata(&browser)
            .await
            .map_err(|_| "NETWORK_ISOLATION_UNAVAILABLE")?
            .is_file()
        {
            return Err("NETWORK_ISOLATION_UNAVAILABLE".into());
        }
        let resources = tokio::task::spawn_blocking(LinuxResources::create)
            .await
            .map_err(|_| "RESOURCE_ISOLATION_UNAVAILABLE")??;
        // The shell consumes one gate line before allocating descendants. CDP is
        // inherited as fd3/4; no unauthenticated TCP debugging endpoint exists.
        let mut command = Command::new("/bin/sh");
        command.args([
            "-c",
            "IFS= read -r gate || exit 1; exec 3<&0 4>&1; exec \"$@\"",
            "aero-native",
            "bwrap",
        ]);
        command.args([
            "--unshare-user",
            "--uid",
            "0",
            "--gid",
            "0",
            "--unshare-net",
            "--unshare-pid",
            "--unshare-ipc",
            "--unshare-uts",
            "--die-with-parent",
            "--new-session",
            "--cap-drop",
            "ALL",
            "--clearenv",
            "--setenv",
            "HOME",
            "/home/browser",
            "--setenv",
            "TMPDIR",
            "/workspace/tmp",
            "--setenv",
            "LANG",
            "C.UTF-8",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/workspace",
            "--dir",
            "/workspace/tmp",
            "--tmpfs",
            "/home",
            "--dir",
            "/home/browser",
            "--tmpfs",
            "/run",
            "--chdir",
            "/workspace",
        ]);
        for directory in [
            "/lib",
            "/lib64",
            "/usr/lib",
            "/usr/lib64",
            "/usr/share/fonts",
            "/usr/share/fontconfig",
            "/usr/share/glib-2.0",
            "/etc/fonts",
            "/etc/ssl/certs",
            "/etc/ld.so.cache",
        ] {
            if std::path::Path::new(directory).exists() {
                command.args(["--ro-bind", directory, directory]);
            }
        }
        let distribution = browser.parent().ok_or("NETWORK_ISOLATION_UNAVAILABLE")?;
        command
            .arg("--ro-bind")
            .arg(distribution)
            .arg(distribution)
            .arg("--")
            .arg(browser);
        command.args([
            "--headless=new",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--remote-debugging-pipe",
            "--user-data-dir=/workspace/profile",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
            "--disable-extensions",
            "--disable-quic",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            "about:blank",
        ]);
        command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .kill_on_drop(true);
        let mut child = command
            .spawn()
            .map_err(|_| "NETWORK_ISOLATION_UNAVAILABLE")?;
        resources.attach(child.id().ok_or("BROWSER_CRASHED")?)?;
        let mut input = child.stdin.take().ok_or("BROWSER_PIPE_ERROR")?;
        let output = BufReader::new(child.stdout.take().ok_or("BROWSER_PIPE_ERROR")?);
        input
            .write_all(b"ready\n")
            .await
            .map_err(|_| "BROWSER_PIPE_ERROR")?;
        let mut session = Self {
            child,
            input,
            output,
            resources,
            policy: std::sync::Arc::new(NetworkPolicy::from_environment()?),
            broker_jobs: tokio::task::JoinSet::new(),
            sockets: websocket::Broker::new(),
            socket_contexts: HashMap::new(),
            socket_handshakes: HashMap::new(),
            read_buffer: Vec::new(),
            next_id: 0,
            pending_background: HashMap::new(),
            pending_sockets: HashSet::new(),
            socket_token: uuid::Uuid::new_v4().simple().to_string(),
            session: String::new(),
            browser_context: String::new(),
            active_target: String::new(),
            main_frame: String::new(),
            tabs: HashMap::new(),
            diagnostics: HashMap::new(),
            context: None,
            generation: String::new(),
            retained_markdown: None,
            serial: 0,
            network_error: None,
            redirect_count: 0,
            loaded: false,
            poisoned: false,
            compact_output: false,
            nonce: tokio::fs::read_to_string("/proc/sys/kernel/random/uuid")
                .await
                .map_err(|_| "ENTROPY_UNAVAILABLE")?
                .trim()
                .replace('-', ""),
        };
        let init = tokio::time::timeout(Duration::from_secs(15), session.initialize()).await;
        match init {
            Ok(Ok(())) => Ok(session),
            Ok(Err(code)) => Err(code),
            Err(_) => Err("BROWSER_START_TIMEOUT".into()),
        }
    }
    #[cfg(target_os = "linux")]
    async fn initialize(&mut self) -> Result<(), String> {
        self.call("Target.setDiscoverTargets", json!({"discover":true}), false)
            .await?;
        let context = self
            .call(
                "Target.createBrowserContext",
                json!({"disposeOnDetach":true}),
                false,
            )
            .await?;
        self.browser_context = context["browserContextId"]
            .as_str()
            .ok_or("CDP_PROTOCOL_ERROR")?
            .into();
        let target = self
            .call(
                "Target.createTarget",
                json!({"url":"about:blank", "browserContextId":context["browserContextId"]}),
                false,
            )
            .await?;
        let attached = self
            .call(
                "Target.attachToTarget",
                json!({"targetId":target["targetId"],"flatten":true}),
                false,
            )
            .await?;
        self.session = attached["sessionId"]
            .as_str()
            .ok_or("CDP_PROTOCOL_ERROR")?
            .into();
        self.active_target = target["targetId"]
            .as_str()
            .ok_or("CDP_PROTOCOL_ERROR")?
            .into();
        self.tabs
            .insert(self.active_target.clone(), self.session.clone());
        self.configure_page().await
    }
    async fn configure_page(&mut self) -> Result<(), String> {
        self.diagnostics.entry(self.session.clone()).or_default();
        self.call("Page.enable", json!({}), true).await?;
        self.call("Runtime.enable", json!({}), true).await?;
        self.call(
            "Runtime.addBinding",
            json!({"name":websocket::BINDING}),
            true,
        )
        .await?;
        self.call(
            "Page.addScriptToEvaluateOnNewDocument",
            json!({"source":websocket::RUNTIME.replace("__AERO_SOCKET_TOKEN__", &self.socket_token)}),
            true,
        )
        .await?;
        let tree = self.call("Page.getFrameTree", json!({}), true).await?;
        self.main_frame = tree["frameTree"]["frame"]["id"]
            .as_str()
            .ok_or("CDP_PROTOCOL_ERROR")?
            .into();
        self.diagnostics
            .get_mut(&self.session)
            .expect("page configured")
            .frame_id = self.main_frame.clone();
        self.call("Network.enable", json!({}), true).await?;
        self.call(
            "Target.setAutoAttach",
            json!({"autoAttach":true,"waitForDebuggerOnStart":true,"flatten":true}),
            true,
        )
        .await?;
        self.call(
            "Browser.setDownloadBehavior",
            json!({"behavior":"deny","browserContextId":self.browser_context}),
            false,
        )
        .await?;
        self.call(
            "Fetch.enable",
            json!({"patterns":[{"urlPattern":"*", "requestStage":"Request"}]}),
            true,
        )
        .await?;
        Ok(())
    }
    async fn send(&mut self, method: &str, params: Value, page: bool) -> Result<u64, String> {
        let session = page.then(|| self.session.clone());
        self.send_to(method, params, session.as_deref()).await
    }
    async fn send_to(
        &mut self,
        method: &str,
        params: Value,
        session: Option<&str>,
    ) -> Result<u64, String> {
        self.next_id = self.next_id.checked_add(1).ok_or("CDP_ID_EXHAUSTED")?;
        let mut frame = json!({"id":self.next_id,"method":method,"params":params});
        if let Some(session) = session {
            frame["sessionId"] = json!(session);
        }
        let mut raw = serde_json::to_vec(&frame).map_err(|_| "CDP_SERIALIZATION_ERROR")?;
        if raw.len() > FRAME_LIMIT {
            return Err("REQUEST_TOO_LARGE".into());
        }
        raw.push(0);
        self.input
            .write_all(&raw)
            .await
            .map_err(|_| "BROWSER_DISCONNECTED")?;
        self.input
            .flush()
            .await
            .map_err(|_| "BROWSER_DISCONNECTED")?;
        Ok(self.next_id)
    }
    async fn background(&mut self, method: &str, params: Value, page: bool) -> Result<(), String> {
        let session = page.then(|| self.session.clone());
        self.background_to(method, params, session.as_deref()).await
    }
    async fn background_to(
        &mut self,
        method: &str,
        params: Value,
        session: Option<&str>,
    ) -> Result<(), String> {
        self.send_background(method, params, session, None).await
    }
    async fn send_background(
        &mut self,
        method: &str,
        params: Value,
        session: Option<&str>,
        subresource: Option<Subresource>,
    ) -> Result<(), String> {
        if self.pending_background.len() >= MAX_PENDING_BACKGROUND {
            return Err("CDP_CAPACITY_EXCEEDED".into());
        }
        let id = self.send_to(method, params, session).await?;
        self.pending_background.insert(id, subresource);
        Ok(())
    }
    async fn read(&mut self) -> Result<Value, String> {
        loop {
            match self.next_activity().await? {
                BrowserActivity::Frame(frame) => return Ok(frame),
                activity => self.apply_activity(activity).await?,
            }
        }
    }
    // This wait can be cancelled. Every write and event mutation happens afterward.
    async fn next_activity(&mut self) -> Result<BrowserActivity, String> {
        let remaining = FRAME_LIMIT.saturating_sub(self.read_buffer.len()) + 1;
        let mut output = (&mut self.output).take(remaining as u64);
        tokio::select! {
            Some(event) = self.sockets.incoming.recv() => return Ok(BrowserActivity::Socket(event)),
            result = self.broker_jobs.join_next(), if !self.broker_jobs.is_empty() => {
                return Ok(BrowserActivity::Http(result.ok_or("CDP_BROKER_FAILED")?.map_err(|_| "CDP_BROKER_FAILED")?));
            }
            result = output.read_until(0, &mut self.read_buffer) => {
                if result.map_err(|_| "BROWSER_DISCONNECTED")? == 0 { return Err("BROWSER_DISCONNECTED".into()); }
            }
        }
        let mut raw = std::mem::take(&mut self.read_buffer);
        if raw.len() > FRAME_LIMIT || raw.last() != Some(&0) {
            return Err("CDP_FRAME_TOO_LARGE".into());
        }
        raw.pop();
        let frame: Value = serde_json::from_slice(&raw).map_err(|_| "CDP_PROTOCOL_ERROR")?;
        if !frame.is_object() {
            return Err("CDP_PROTOCOL_ERROR".into());
        }
        Ok(BrowserActivity::Frame(frame))
    }
    async fn apply_activity(&mut self, activity: BrowserActivity) -> Result<(), String> {
        match activity {
            BrowserActivity::Socket(event) => self.socket_event(event).await,
            BrowserActivity::Frame(frame) => {
                if let Some(id) = frame["id"].as_u64() {
                    self.background_response(id, &frame).await
                } else {
                    self.event(frame).await
                }
            }
            BrowserActivity::Http(BrokerResult {
                session_id,
                request_id,
                main_frame,
                subresource,
                result,
            }) => {
                if !self.diagnostics.contains_key(&session_id) {
                    return Ok(());
                }
                match result {
                    Ok(response) => {
                        if main_frame
                            && session_id == self.session
                            && response["responseCode"]
                                .as_u64()
                                .is_some_and(|status| status >= 400)
                        {
                            self.network_error = Some("HTTP_ERROR".into());
                        }
                        self.send_background(
                            "Fetch.fulfillRequest",
                            response,
                            Some(&session_id),
                            subresource,
                        )
                        .await
                    }
                    Err(code) => {
                        if main_frame && session_id == self.session {
                            self.network_error = Some(code);
                        }
                        self.send_background(
                            "Fetch.failRequest",
                            json!({"requestId":request_id,"errorReason":"BlockedByClient"}),
                            Some(&session_id),
                            subresource,
                        )
                        .await
                    }
                }
            }
        }
    }
    async fn call(&mut self, method: &str, params: Value, page: bool) -> Result<Value, String> {
        let id = self.send(method, params, page).await?;
        loop {
            let frame = self.read().await?;
            if let Some(response_id) = frame["id"].as_u64() {
                if response_id == id {
                    if frame.get("error").is_some() {
                        if method == "Runtime.evaluate"
                            && frame["error"]["message"].as_str().is_some_and(|message| {
                                let message = message.to_ascii_lowercase();
                                message.contains("timed out") || message.contains("terminated")
                            })
                        {
                            return Err("EVALUATION_TIMEOUT".into());
                        }
                        return Err("CDP_OPERATION_FAILED".into());
                    }
                    return frame
                        .get("result")
                        .cloned()
                        .ok_or_else(|| "CDP_PROTOCOL_ERROR".into());
                }
                self.background_response(response_id, &frame).await?;
            } else {
                self.event(frame).await?;
            }
        }
    }
    async fn background_response(&mut self, id: u64, frame: &Value) -> Result<(), String> {
        if let Some((key, mut payload)) = self.socket_handshakes.remove(&id) {
            if !self
                .socket_contexts
                .contains_key(&(key.session.clone(), key.context))
            {
                return Ok(());
            }
            if frame.get("error").is_some() {
                return self
                    .socket_event(websocket::Event {
                        key,
                        value: json!({"type":"closed"}),
                    })
                    .await;
            }
            let header = frame["result"]["cookies"]
                .as_array()
                .ok_or("CDP_PROTOCOL_ERROR")?
                .iter()
                .filter(|cookie| cookie.get("partitionKey").is_none())
                .filter_map(|cookie| {
                    Some(format!(
                        "{}={}",
                        cookie["name"].as_str()?,
                        cookie["value"].as_str()?
                    ))
                })
                .collect::<Vec<_>>()
                .join("; ");
            payload["cookies"] = json!(header);
            if !self
                .sockets
                .start(key.clone(), self.policy.clone(), payload)
            {
                return self
                    .socket_event(websocket::Event {
                        key,
                        value: json!({"type":"closed"}),
                    })
                    .await;
            }
            return Ok(());
        }
        // Navigation may retire the execution context before a socket dispatch runs.
        if self.pending_sockets.remove(&id) {
            return Ok(());
        }
        let subresource = self
            .pending_background
            .remove(&id)
            .ok_or("CDP_CORRELATION_ERROR")?;
        if frame.get("error").is_some()
            && !subresource.is_some_and(|request| request.retired(frame, &self.diagnostics))
        {
            return Err("CDP_BROKER_FAILED".into());
        }
        Ok(())
    }
    async fn event(&mut self, event: Value) -> Result<(), String> {
        let session_id = event["sessionId"].as_str().unwrap_or_default();
        let active = session_id == self.session;
        match event["method"].as_str() {
            Some("Runtime.executionContextCreated") => {
                let context = &event["params"]["context"];
                if context["auxData"]["isDefault"] == true
                    && self.tabs.values().any(|id| id == session_id)
                {
                    if let (Some(id), Some(origin)) =
                        (context["id"].as_u64(), context["origin"].as_str())
                    {
                        if self.socket_contexts.len() < 128 {
                            self.socket_contexts.insert(
                                (session_id.to_string(), id),
                                (
                                    origin.to_string(),
                                    context["auxData"]["frameId"]
                                        .as_str()
                                        .unwrap_or_default()
                                        .to_string(),
                                ),
                            );
                        }
                    }
                }
            }
            Some("Runtime.executionContextDestroyed") => {
                if let Some(id) = event["params"]["executionContextId"].as_u64() {
                    self.sockets.clear_context(session_id, Some(id));
                    self.socket_contexts.remove(&(session_id.to_string(), id));
                }
            }
            Some("Runtime.executionContextsCleared") => {
                self.sockets.clear_context(session_id, None);
                self.socket_contexts
                    .retain(|(session, _), _| session != session_id);
            }
            Some("Runtime.bindingCalled") if event["params"]["name"] == websocket::BINDING => {
                return self.socket_binding(&event).await;
            }
            _ => {}
        }
        if let Some(diagnostics) = self.diagnostics.get_mut(session_id) {
            diagnostics.event(
                event["method"].as_str().unwrap_or_default(),
                &event["params"],
            );
        }
        if event["method"] == "Target.attachedToTarget" {
            let child = event["params"]["sessionId"]
                .as_str()
                .ok_or("CDP_PROTOCOL_ERROR")?
                .to_string();
            let kind = event["params"]["targetInfo"]["type"]
                .as_str()
                .unwrap_or_default();
            if kind == "service_worker" {
                if self.diagnostics.len() >= 64 {
                    return Err("CDP_CAPACITY_EXCEEDED".into());
                }
                self.diagnostics.entry(child.clone()).or_default();
                self.background_to("Network.enable", json!({}), Some(&child))
                    .await?;
                self.background_to(
                    "Fetch.enable",
                    json!({"patterns":[{"urlPattern":"*","requestStage":"Request"}]}),
                    Some(&child),
                )
                .await?;
                self.background_to(
                    "Target.setAutoAttach",
                    json!({"autoAttach":true,"waitForDebuggerOnStart":true,"flatten":true}),
                    Some(&child),
                )
                .await?;
            }
            self.background_to("Runtime.runIfWaitingForDebugger", json!({}), Some(&child))
                .await?;
            return Ok(());
        }
        if event["method"] == "Target.detachedFromTarget" {
            if let Some(child) = event["params"]["sessionId"].as_str() {
                if !self.tabs.values().any(|session| session == child) {
                    self.diagnostics.remove(child);
                }
            }
        }
        if !session_id.is_empty()
            && !active
            && (event["method"] != "Fetch.requestPaused"
                || !self.diagnostics.contains_key(session_id))
        {
            return Ok(());
        }
        match event["method"].as_str() {
            Some("Fetch.requestPaused") => {
                let params = &event["params"];
                if active && params.get("redirectedRequestId").is_some() {
                    self.redirect_count += 1;
                    if self.redirect_count > 5 {
                        self.network_error = Some("TOO_MANY_REDIRECTS".into());
                    }
                }
                if self.broker_jobs.len() >= MAX_NETWORK_BROKER_JOBS {
                    return Err("CDP_CAPACITY_EXCEEDED".into());
                }
                let params = params.clone();
                let policy = self.policy.clone();
                let error = if active {
                    self.network_error.clone()
                } else {
                    None
                };
                let main_frame = active
                    && params["resourceType"].as_str() == Some("Document")
                    && params["frameId"].as_str() == Some(self.main_frame.as_str());
                let subresource = self
                    .diagnostics
                    .get(session_id)
                    .and_then(|page| Subresource::paused(session_id, &params, page));
                let session_id = session_id.to_string();
                self.broker_jobs.spawn(async move {
                    let id = params["requestId"].as_str().unwrap_or_default().to_string();
                    let result = match error {
                        Some(code) => Err(code),
                        None => policy.fulfill(&params).await,
                    };
                    BrokerResult {
                        session_id,
                        request_id: id,
                        main_frame,
                        subresource,
                        result,
                    }
                });
            }
            Some("Page.domContentEventFired") => self.loaded = true,
            Some("Page.frameNavigated")
                if event["params"]["type"].as_str() == Some("BackForwardCacheRestore") =>
            {
                self.loaded = true
            }
            Some("Inspector.targetCrashed" | "Target.targetCrashed" | "Inspector.detached") => {
                return Err("BROWSER_CRASHED".into())
            }
            Some("Runtime.executionContextsCleared") => {
                self.context = None;
                self.invalidate_document();
            }
            Some("Target.targetCreated") => {
                let target = &event["params"]["targetInfo"];
                if target["type"].as_str() == Some("page") && target["openerId"].is_string() {
                    self.background(
                        "Target.closeTarget",
                        json!({"targetId":target["targetId"]}),
                        false,
                    )
                    .await?;
                }
            }
            _ => {}
        }
        Ok(())
    }
    async fn evaluate(&mut self, expression: String) -> Result<Value, String> {
        let context = self.context.ok_or("STALE_ACTION_ID")?;
        let result = self
            .call(
                "Runtime.evaluate",
                json!({"expression":expression,"contextId":context,"returnByValue":true,"awaitPromise":true}),
                true,
            )
            .await?;
        if result.get("exceptionDetails").is_some() {
            return Err("ACTION_CONTEXT_FAILED".into());
        }
        result["result"]
            .get("value")
            .cloned()
            .ok_or_else(|| "CDP_PROTOCOL_ERROR".into())
    }
    async fn refresh_action_world(&mut self) -> Result<(), String> {
        let frame = self.call("Page.getFrameTree", json!({}), true).await?;
        let world = self
            .call(
                "Page.createIsolatedWorld",
                json!({
                    "frameId": frame["frameTree"]["frame"]["id"],
                    "worldName": "AeroBrowse actions"
                }),
                true,
            )
            .await?;
        self.context = Some(
            world["executionContextId"]
                .as_u64()
                .ok_or("CDP_PROTOCOL_ERROR")?,
        );
        Ok(())
    }
    async fn live_snapshot(&mut self) -> Result<Value, String> {
        self.capture_snapshot(0).await
    }
    async fn capture_snapshot(&mut self, wait_ms: u32) -> Result<Value, String> {
        if let Some(code) = &self.network_error {
            return Err(code.clone());
        }
        self.retained_markdown = None;
        self.refresh_action_world().await?;
        let bootstrap = format!(
            "if(globalThis.__aeroState)globalThis.__aeroState.dispose();globalThis.__aeroState={ACTION_RUNTIME};true"
        );
        if let Err(code) = self.evaluate(bootstrap.clone()).await {
            if code != "STALE_ACTION_ID" {
                return Err(code);
            }
            self.refresh_action_world().await?;
            self.evaluate(bootstrap).await?;
        }
        self.serial = self.serial.checked_add(1).ok_or("GENERATION_EXHAUSTED")?;
        self.generation = format!(
            "{:016x}{:016x}",
            u64::from_str_radix(self.nonce.get(..16).ok_or("ENTROPY_UNAVAILABLE")?, 16)
                .map_err(|_| "ENTROPY_UNAVAILABLE")?,
            self.serial
        );
        let live = self
            .evaluate(format!(
                "globalThis.__aeroState.snapshot({},{MAX_BYTES},{wait_ms})",
                json!(self.generation)
            ))
            .await?;
        if let Some(error) = live.get("error") {
            return Err(match error.as_str() {
                Some("FRAME_TIMEOUT") => "FRAME_TIMEOUT",
                Some("CONTENT_TIMEOUT") => "CONTENT_TIMEOUT",
                _ => "HTML_TOO_LARGE",
            }
            .into());
        }
        let url = live["url"].as_str().ok_or("SNAPSHOT_FAILED")?;
        self.policy.parse(url)?;
        let html = live["html"].as_str().ok_or("SNAPSHOT_FAILED")?;
        let parsed = SemanticPruner::prune_live(html, url, !self.compact_output)?;
        let mut result = serde_json::to_value(parsed).map_err(|_| "SERIALIZATION_ERROR")?;
        result["success"] = json!(true);
        result["url"] = json!(url);
        result["engine"] = json!("fidelity");
        result["actions"] = live["actions"].clone();
        result["generation"] = json!(self.generation);
        result["tab_id"] = json!(self.active_target);
        result["input_mode"] = json!("synthetic_dom");
        self.retained_markdown = result["markdown"].as_str().map(str::to_owned);
        Ok(result)
    }
    async fn navigate_inner(&mut self, url: &str) -> Result<Value, String> {
        self.policy.parse(url)?;
        self.network_error = None;
        self.redirect_count = 0;
        self.loaded = false;
        self.context = None;
        self.invalidate_document();
        let result = self.call("Page.navigate", json!({"url":url}), true).await?;
        if result.get("errorText").is_some() {
            return Err(self
                .network_error
                .clone()
                .unwrap_or_else(|| "NAVIGATION_FAILED".into()));
        }
        // Both an old document's pause and its error reply can arrive between
        // Page.navigate's acknowledgement and Page.frameNavigated.
        if let Some(loader) = result["loaderId"].as_str() {
            if let Some(page) = self.diagnostics.get_mut(&self.session) {
                page.navigating_to = Some(loader.into());
            }
        }
        self.wait_loaded().await?;
        self.capture_snapshot(400).await
    }
    fn check_session(&self) -> Result<(), String> {
        if self.poisoned {
            return Err("SESSION_CLOSED".into());
        }
        #[cfg(target_os = "linux")]
        self.resources.healthy()?;
        Ok(())
    }

    // Page tools may retire action IDs without replacing the document. A
    // navigation or tab change also retires its captured text.
    fn invalidate_document(&mut self) {
        self.generation.clear();
        self.retained_markdown = None;
    }

    pub(crate) fn retained_markdown(&self) -> Result<&str, String> {
        self.check_session()?;
        self.retained_markdown
            .as_deref()
            .ok_or_else(|| "NO_ACTIVE_PAGE".into())
    }

    pub(crate) async fn bounded(&mut self, operation: &Value) -> Result<Value, String> {
        self.check_session()?;
        let compact = match operation.get("compact") {
            None => false,
            Some(value) => value.as_bool().ok_or("INVALID_ARGUMENT")?,
        };
        self.compact_output = compact;
        let result = tokio::time::timeout(OPERATION_TIMEOUT, self.execute(operation)).await;
        match result {
            Ok(Ok(value)) => Ok(if compact {
                page_tools::compact_snapshot(value)
            } else {
                value
            }),
            Ok(Err(code)) => {
                if [
                    "BROWSER_CRASHED",
                    "BROWSER_DISCONNECTED",
                    "CDP_CORRELATION_ERROR",
                    "CDP_FRAME_TOO_LARGE",
                    "CDP_PROTOCOL_ERROR",
                    "CDP_CAPACITY_EXCEEDED",
                ]
                .contains(&code.as_str())
                {
                    self.poisoned = true;
                    self.child
                        .start_kill()
                        .map_err(|_| "BROWSER_TERMINATION_FAILED")?;
                }
                Err(code)
            }
            Err(_) => {
                self.poisoned = true;
                self.child
                    .start_kill()
                    .map_err(|_| "BROWSER_TERMINATION_FAILED")?;
                Err("TIMEOUT".into())
            }
        }
    }
    pub(crate) async fn capture_page(
        &mut self,
        url: &str,
        viewport: Option<(u32, u32)>,
        full_page: bool,
    ) -> Result<(Value, Vec<u8>), String> {
        self.check_session()?;
        tokio::time::timeout(OPERATION_TIMEOUT, async {
            if let Some((width, height)) = viewport {
                self.call(
                    "Emulation.setDeviceMetricsOverride",
                    json!({
                        "width":width,"height":height,"deviceScaleFactor":1,"mobile":false
                    }),
                    true,
                )
                .await?;
            }
            let page = self.navigate(url).await?;
            let (_, png) = self.capture_png(full_page).await?;
            self.check_session()?;
            Ok((page, png))
        })
        .await
        .map_err(|_| "TIMEOUT")?
    }

    async fn capture_png(&mut self, full_page: bool) -> Result<(Value, Vec<u8>), String> {
        if self.context.is_none() {
            self.refresh_action_world().await?;
        }
        self.evaluate(
            concat!(
                include_str!("../../aerobrowse/screenshot_ready.js"),
                "\nwaitForScreenshot()"
            )
            .to_owned(),
        )
        .await?;
        let mut params = json!({"format":"png"});
        if full_page {
            let layout = self.call("Page.getLayoutMetrics", json!({}), true).await?;
            let size = &layout["cssContentSize"];
            let width = size["width"].as_f64().ok_or("SCREENSHOT_FAILED")?.ceil();
            let height = size["height"].as_f64().ok_or("SCREENSHOT_FAILED")?.ceil();
            if !(1.0..=16384.0).contains(&width)
                || !(1.0..=16384.0).contains(&height)
                || width * height > 16_777_216.0
            {
                return Err("RESPONSE_TOO_LARGE".into());
            }
            params["captureBeyondViewport"] = json!(true);
            params["clip"] = json!({"x":0,"y":0,"width":width,"height":height,"scale":1});
        }
        let result = self.call("Page.captureScreenshot", params, true).await?;
        let encoded = result["data"].as_str().ok_or("SCREENSHOT_FAILED")?;
        if encoded.len() > MAX_BYTES * 2 {
            return Err("RESPONSE_TOO_LARGE".into());
        }
        let png = STANDARD.decode(encoded).map_err(|_| "SCREENSHOT_FAILED")?;
        if !png.starts_with(b"\x89PNG\r\n\x1a\n") {
            return Err("SCREENSHOT_FAILED".into());
        }
        Ok((result, png))
    }

    pub async fn navigate(&mut self, url: &str) -> Result<Value, String> {
        self.bounded(&json!({"operation":"navigate","url":url}))
            .await
    }
    async fn execute(&mut self, request: &Value) -> Result<Value, String> {
        match request["operation"].as_str().ok_or("INVALID_REQUEST")? {
            "navigate" => {
                self.navigate_inner(request["url"].as_str().ok_or("INVALID_URL")?)
                    .await
            }
            "snapshot" => self.live_snapshot().await,
            "pdf" => self.pdf(request).await,
            "evaluate" => self.page_evaluate(request).await,
            "storage" => self.storage(request).await,
            "cookies" => self.cookies(request).await,
            "transfer" => self.portable_data(request).await,
            "session_state" | "download" => self.portable_data(request).await,
            "upload" => self.upload(request).await,
            "authorization" => {
                let origin = request["origin"].as_str().ok_or("INVALID_ARGUMENT")?;
                let value = match request.get("value") {
                    None | Some(Value::Null) => None,
                    Some(Value::String(value)) => Some(value.as_str()),
                    _ => return Err("INVALID_ARGUMENT".into()),
                };
                self.policy.authorization(origin, value).await
            }
            "back" => self.history(-1).await,
            "forward" => self.history(1).await,
            "reload" => {
                self.context = None;
                self.invalidate_document();
                self.loaded = false;
                self.network_error = None;
                self.redirect_count = 0;
                self.call("Page.reload", json!({}), true).await?;
                self.wait_loaded().await?;
                self.live_snapshot().await
            }
            "tabs" | "new_tab" | "switch_tab" | "close_tab" => self.tab_operation(request).await,
            "network_requests" | "console_messages" => self.page_diagnostics(request).await,
            "wait" if request.get("name").is_some() => self.discovery_wait(request).await,
            "click" | "fill" | "select" | "check" | "press" | "wait" => {
                let operation = request["operation"].as_str().ok_or("INVALID_REQUEST")?;
                let id = request["action_id"].as_str().ok_or("INVALID_ACTION_ID")?;
                let generation = request["generation"].as_str().ok_or("STALE_ACTION_ID")?;
                if generation != self.generation
                    || !id.starts_with(&(self.generation.clone() + ":"))
                {
                    return Err("STALE_ACTION_ID".into());
                }
                let value = &request["value"];
                if ["fill", "select", "press"].contains(&operation) && !value.is_string() {
                    return Err("INVALID_ARGUMENT".into());
                }
                if operation == "check" && !value.is_boolean() {
                    return Err("INVALID_ARGUMENT".into());
                }
                if value.as_str().is_some_and(|value| value.len() > 65536) {
                    return Err("REQUEST_TOO_LARGE".into());
                }
                let args =
                    json!({"id":id,"generation":generation,"operation":operation,"value":value});
                let result = self
                    .evaluate(format!("globalThis.__aeroState.perform({args})"))
                    .await?;
                if result["success"].as_bool() != Some(true) {
                    return Err(result["error"]["code"]
                        .as_str()
                        .unwrap_or("ACTION_FAILED")
                        .into());
                }
                self.live_snapshot().await
            }
            "scroll" => {
                let x = request["x"].as_i64().unwrap_or(0);
                let y = request["y"].as_i64().unwrap_or(600);
                if x.unsigned_abs() > 10000 || y.unsigned_abs() > 10000 {
                    return Err("INVALID_ARGUMENT".into());
                }
                self.evaluate(format!("window.scrollBy({x},{y});true"))
                    .await?;
                self.live_snapshot().await
            }
            "screenshot" => {
                let (result, _) = self.capture_png(false).await?;
                Ok(json!({"success":true,"mime_type":"image/png","data":result["data"]}))
            }
            _ => Err("UNSUPPORTED_OPERATION".into()),
        }
    }
    async fn tab_operation(&mut self, request: &Value) -> Result<Value, String> {
        match request["operation"].as_str().ok_or("INVALID_ARGUMENT")? {
            "tabs" => Ok(
                json!({"success":true,"active_tab_id":self.active_target,"tabs":self.tabs.keys().map(|id| json!({"tab_id":id,"active":id==&self.active_target})).collect::<Vec<_>>()}),
            ),
            "new_tab" => {
                let url = request["url"].as_str().ok_or("INVALID_URL")?;
                self.policy.parse(url)?;
                if self.tabs.len() >= 8 {
                    return Err("TAB_LIMIT".into());
                }
                let target = self
                    .call(
                        "Target.createTarget",
                        json!({"url":"about:blank","browserContextId":self.browser_context}),
                        false,
                    )
                    .await?;
                let target = target["targetId"]
                    .as_str()
                    .ok_or("CDP_PROTOCOL_ERROR")?
                    .to_owned();
                let attached = self
                    .call(
                        "Target.attachToTarget",
                        json!({"targetId":target,"flatten":true}),
                        false,
                    )
                    .await?;
                let session = attached["sessionId"]
                    .as_str()
                    .ok_or("CDP_PROTOCOL_ERROR")?
                    .to_owned();
                self.tabs.insert(target.clone(), session.clone());
                self.session = session;
                self.active_target = target;
                self.context = None;
                self.invalidate_document();
                self.configure_page().await?;
                self.navigate_inner(url).await
            }
            "switch_tab" | "close_tab" => {
                let id = request["tab_id"].as_str().ok_or("INVALID_TAB_ID")?;
                let session = self.tabs.get(id).ok_or("TAB_NOT_FOUND")?.clone();
                if request["operation"] == "close_tab" {
                    self.call("Target.closeTarget", json!({"targetId":id}), false)
                        .await?;
                    self.tabs.remove(id);
                    self.sockets.clear_context(&session, None);
                    self.socket_contexts.retain(|(id, _), _| id != &session);
                    self.diagnostics.remove(&session);
                    if id != self.active_target {
                        return Ok(json!({"success":true,"active_tab_id":self.active_target}));
                    }
                    if let Some((target, session)) = self.tabs.iter().next() {
                        self.active_target = target.clone();
                        self.session = session.clone();
                    } else {
                        self.active_target.clear();
                        self.session.clear();
                        self.context = None;
                        self.invalidate_document();
                        return Ok(json!({"success":true,"tabs":[]}));
                    }
                } else {
                    self.active_target = id.to_string();
                    self.session = session;
                }
                self.context = None;
                self.invalidate_document();
                self.loaded = false;
                self.network_error = None;
                let tree = self.call("Page.getFrameTree", json!({}), true).await?;
                self.main_frame = tree["frameTree"]["frame"]["id"]
                    .as_str()
                    .ok_or("CDP_PROTOCOL_ERROR")?
                    .into();
                self.live_snapshot().await
            }
            _ => Err("UNSUPPORTED_OPERATION".into()),
        }
    }
    async fn history(&mut self, delta: i64) -> Result<Value, String> {
        let history = self
            .call("Page.getNavigationHistory", json!({}), true)
            .await?;
        let index = history["currentIndex"]
            .as_i64()
            .ok_or("CDP_PROTOCOL_ERROR")?
            + delta;
        let entries = history["entries"].as_array().ok_or("CDP_PROTOCOL_ERROR")?;
        let entry = entries
            .get(usize::try_from(index).map_err(|_| "HISTORY_BOUNDARY")?)
            .ok_or("HISTORY_BOUNDARY")?;
        self.policy
            .parse(entry["url"].as_str().ok_or("INVALID_URL")?)?;
        let entry_id = entry["id"].clone();
        self.context = None;
        self.invalidate_document();
        self.loaded = false;
        self.network_error = None;
        self.redirect_count = 0;
        self.call(
            "Page.navigateToHistoryEntry",
            json!({"entryId":entry_id}),
            true,
        )
        .await?;
        self.wait_loaded().await?;
        self.live_snapshot().await
    }
    async fn wait_loaded(&mut self) -> Result<(), String> {
        while !self.loaded {
            let event = self.read().await?;
            if let Some(id) = event["id"].as_u64() {
                self.background_response(id, &event).await?;
            } else {
                self.event(event).await?;
            }
        }
        Ok(())
    }
    async fn discovery_wait(&mut self, request: &Value) -> Result<Value, String> {
        let name = request["name"].as_str().ok_or("INVALID_ARGUMENT")?;
        let timeout = request["timeout_ms"].as_u64().unwrap_or(5000);
        if name.is_empty()
            || name.len() > 512
            || !(1..=30000).contains(&timeout)
            || request.get("action_id").is_some()
            || request.get("generation").is_some()
        {
            return Err("INVALID_ARGUMENT".into());
        }
        let role = request
            .get("role")
            .map(|role| role.as_str().ok_or("INVALID_ARGUMENT"))
            .transpose()?;
        let deadline = tokio::time::Instant::now() + Duration::from_millis(timeout);
        let mut current_url: Option<String> = None;
        loop {
            let mut page = self.live_snapshot().await?;
            let url = page["url"].as_str().ok_or("NAVIGATION_FAILED")?.to_string();
            if current_url.as_ref().is_some_and(|old| old != &url) {
                return Err("PAGE_NAVIGATED".into());
            }
            current_url = Some(url);
            let matches = page["actions"]
                .as_array()
                .ok_or("CDP_PROTOCOL_ERROR")?
                .iter()
                .filter(|action| {
                    action["accessible_name"].as_str() == Some(name)
                        && action["disabled"].as_bool() != Some(true)
                        && role.is_none_or(|role| action["role"].as_str() == Some(role))
                })
                .map(|action| action["id"].clone())
                .collect::<Vec<_>>();
            if !matches.is_empty() {
                page["wait"] = json!({"matched_action_ids":matches});
                return Ok(page);
            }
            if tokio::time::Instant::now() >= deadline {
                return Err("WAIT_TIMEOUT".into());
            }
            tokio::time::sleep(Duration::from_millis(50)).await;
        }
    }
    pub(crate) async fn close(mut self) -> Result<(), String> {
        for session in self.tabs.values() {
            self.sockets.clear_context(session, None);
        }
        self.broker_jobs.abort_all();
        self.child
            .start_kill()
            .map_err(|_| "BROWSER_TERMINATION_FAILED")?;
        tokio::time::timeout(Duration::from_secs(5), self.child.wait())
            .await
            .map_err(|_| "BROWSER_TERMINATION_FAILED")?
            .map_err(|_| "BROWSER_TERMINATION_FAILED")?;
        Ok(())
    }
}

pub async fn run_session() -> Result<(), String> {
    let mut input = BufReader::new(tokio::io::stdin());
    let output = NativeOutput::new()?;
    let mut browser: Option<FidelitySession> = None;
    loop {
        // An idle connection may stay open; partial frames have an absolute deadline.
        let mut first = [0_u8; 1];
        let count = if let Some(session) = browser.as_mut() {
            loop {
                tokio::select! {
                    result = input.read(&mut first) => break result.map_err(|_| "INPUT_CLOSED")?,
                    result = session.next_activity() => session.apply_activity(result?).await?,
                }
            }
        } else {
            input.read(&mut first).await.map_err(|_| "INPUT_CLOSED")?
        };
        if count == 0 {
            break;
        }
        let mut frame = vec![first[0]];
        if first[0] != b'\n' {
            tokio::time::timeout(
                Duration::from_secs(10),
                (&mut input)
                    .take(INPUT_FRAME_LIMIT as u64)
                    .read_until(b'\n', &mut frame),
            )
            .await
            .map_err(|_| "INPUT_TIMEOUT")?
            .map_err(|_| "INPUT_CLOSED")?;
        }
        if frame.len() > INPUT_FRAME_LIMIT || frame.last() != Some(&b'\n') {
            return Err("REQUEST_TOO_LARGE".into());
        }
        let request: Value = match serde_json::from_slice(&frame) {
            Ok(value) => value,
            Err(_) => {
                output
                    .write(b"{\"id\":null,\"success\":false,\"error\":{\"code\":\"INVALID_JSON\",\"message\":\"Invalid request\"}}\n")
                    .await
                    .map_err(|_| "OUTPUT_CLOSED")?;
                continue;
            }
        };
        let id = request.get("id").cloned().unwrap_or(Value::Null);
        if !(id.is_u64() || id.as_str().is_some_and(|value| value.len() <= 128)) {
            return Err("INVALID_REQUEST_ID".into());
        }
        let result = if request["operation"].as_str() == Some("close") {
            if let Some(session) = browser.take() {
                session.close().await.map(|()| json!({"success":true}))
            } else {
                Ok(json!({"success":true}))
            }
        } else {
            if browser.is_none() {
                match FidelitySession::launch().await {
                    Ok(session) => browser = Some(session),
                    Err(code) => {
                        let response = json!({"id":id,"success":false,"error":{"code":code,"message":"Native browser unavailable"}});
                        output
                            .write(format!("{response}\n").as_bytes())
                            .await
                            .map_err(|_| "OUTPUT_CLOSED")?;
                        continue;
                    }
                }
            }
            match browser.as_mut() {
                Some(session) => session.bounded(&request).await,
                None => Err("SESSION_CLOSED".into()),
            }
        };
        let mut response = match result {
            Ok(value) => value,
            Err(code) => {
                json!({"success":false,"error":{"code":code,"message":"Operation failed"}})
            }
        };
        response["id"] = id;
        let raw = format!("{response}\n");
        if raw.len() > FRAME_LIMIT {
            return Err("RESPONSE_TOO_LARGE".into());
        }
        tokio::time::timeout(Duration::from_secs(10), output.write(raw.as_bytes()))
            .await
            .map_err(|_| "OUTPUT_TIMEOUT")?
            .map_err(|_| "OUTPUT_CLOSED")?;
    }
    if let Some(session) = browser {
        session.close().await?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(not(target_os = "linux"))]
    #[tokio::test]
    async fn unsupported_platforms_fail_closed_before_browser_launch() {
        let result = FidelitySession::launch().await;
        assert!(matches!(result, Err(code) if code == "NETWORK_ISOLATION_UNAVAILABLE"));
    }

    #[test]
    fn only_retired_subresource_interceptions_are_discarded() {
        let mut pages = HashMap::new();
        let mut page = diagnostics::PageDiagnostics::default();
        page.event(
            "Page.frameNavigated",
            &json!({"frame":{"id":"main","loaderId":"old"}}),
        );
        let resource = json!({"frameId":"main", "resourceType":"Image"});
        let request = Subresource::paused("tab", &resource, &page).unwrap();
        let document = json!({"frameId":"main", "resourceType":"Document"});
        assert!(Subresource::paused("tab", &document, &page).is_none());
        let mut reply =
            json!({"sessionId":"tab", "error":{"code":-32602,"message":"Invalid InterceptionId."}});
        page.event(
            "Network.requestWillBeSent",
            &json!({"type":"Document","frameId":"main","loaderId":"new"}),
        );
        pages.insert("tab".into(), page);
        assert!(!request.retired(&reply, &pages));
        pages.get_mut("tab").unwrap().navigating_to = Some("new".into());
        let late = Subresource::paused("tab", &resource, &pages["tab"]).unwrap();
        assert!(late.retired(&reply, &pages));
        pages.get_mut("tab").unwrap().event(
            "Page.frameNavigated",
            &json!({"frame":{"id":"main","loaderId":"new"}}),
        );
        assert!(request.retired(&reply, &pages));
        assert!(late.retired(&reply, &pages));
        let current = Subresource::paused("tab", &resource, &pages["tab"]).unwrap();
        assert!(!current.retired(&reply, &pages));
        reply["sessionId"] = json!("other");
        assert!(!request.retired(&reply, &pages));
        reply["sessionId"] = json!("tab");
        reply["error"]["code"] = json!(-32000);
        assert!(!request.retired(&reply, &pages));
        reply["error"]["code"] = json!(-32602);
        reply["error"]["message"] = json!("Invalid parameters");
        assert!(!request.retired(&reply, &pages));
    }

    #[test]
    fn shared_actions_require_exact_nodes_and_generation() {
        assert!(ACTION_RUNTIME.contains("state.nodes.get(args.id)"));
        assert!(ACTION_RUNTIME.contains("STALE_ACTION_ID"));
        assert!(!ACTION_RUNTIME.contains("data-aero-id"));
    }
}
