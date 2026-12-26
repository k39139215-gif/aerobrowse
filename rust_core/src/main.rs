//! Native browser commands fail closed. Markdown is the plain-text CLI output.
mod fidelity;
mod mcp;
mod native_browser;
mod native_mcp;
mod native_network;

use aerobrowse::cli::{run_stdio_session, security, TurboEngine};
use clap::{Parser, Subcommand};
use serde_json::json;
use std::io::{self, Write};
use std::process::ExitCode;

#[derive(Parser)]
#[command(
    name = "aerobrowse",
    version,
    about = "Bounded HTTP retrieval and owned MCP browser sessions"
)]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}
#[derive(Subcommand)]
enum Commands {
    Fetch {
        url: String,
        #[arg(short, long)]
        fidelity: bool,
    },
    /// Fetch a page and write only its extracted Markdown.
    Markdown {
        url: String,
        /// Report original and extracted cl100k_base token counts on stderr.
        #[arg(long)]
        tokens: bool,
    },
    /// Persistent bounded HTTP retrieval over newline-delimited JSON.
    TurboSession,
    #[cfg(all(feature = "native-js", target_os = "linux"))]
    #[command(hide = true)]
    JsWorker,
    Click {
        url: String,
        action_id: usize,
    },
    Fill {
        url: String,
        action_id: usize,
        text: String,
    },
    /// Persistent correlated native browser session over bounded newline JSON.
    NativeSession,
    /// Native MCP tools over stdio using the isolated Rust browser.
    NativeMcp,
    #[command(hide = true)]
    NativeGuardian {
        path: std::path::PathBuf,
    },
    Mcp,
}

#[tokio::main]
async fn main() -> ExitCode {
    let result = match Cli::parse().command {
        #[cfg(all(feature = "native-js", target_os = "linux"))]
        Commands::JsWorker => return aerobrowse::cli::run_worker(),
        Commands::Fetch { url, fidelity } => {
            if fidelity {
                match fidelity::FidelitySession::launch().await {
                    Err(code) => Err(code),
                    Ok(mut session) => session.navigate(&url).await.and_then(|v| {
                        serde_json::to_value(v).map_err(|_| "SERIALIZATION_ERROR".into())
                    }),
                }
            } else {
                TurboEngine::default().fetch(&url).await.and_then(|value| {
                    if value.needs_fidelity {
                        return Err("FIDELITY_REQUIRED: use the isolated Python engine".into());
                    }
                    serde_json::to_value(value).map_err(|_| "SERIALIZATION_ERROR".into())
                })
            }
        }
        Commands::Markdown { url, tokens } => {
            return match markdown(&url, tokens).await {
                Ok(()) => ExitCode::SUCCESS,
                Err(code) => {
                    eprintln!("{code}");
                    ExitCode::FAILURE
                }
            };
        }
        Commands::TurboSession => {
            return if run_stdio_session().await.is_ok() {
                ExitCode::SUCCESS
            } else {
                eprintln!("TURBO_SESSION_FAILED");
                ExitCode::FAILURE
            };
        }
        Commands::Click { url, action_id } => {
            if let Err(code) = security::parse_url(&url) {
                Err(code)
            } else {
                let _ = action_id;
                Err("STALE_ACTION_ID: use native-session with a live generation".into())
            }
        }
        Commands::Fill {
            url,
            action_id,
            text,
        } => {
            if let Err(code) = security::parse_url(&url) {
                Err(code)
            } else {
                let _ = (action_id, text);
                Err("STALE_ACTION_ID: use native-session with a live generation".into())
            }
        }
        Commands::NativeGuardian { path } => {
            return if native_browser::guardian(path).is_ok() {
                ExitCode::SUCCESS
            } else {
                ExitCode::FAILURE
            };
        }
        Commands::NativeSession => {
            return if fidelity::run_session().await.is_ok() {
                ExitCode::SUCCESS
            } else {
                ExitCode::FAILURE
            };
        }
        Commands::NativeMcp => {
            return if native_mcp::run().await.is_ok() {
                ExitCode::SUCCESS
            } else {
                eprintln!("NATIVE_MCP_RUNTIME_FAILED");
                ExitCode::FAILURE
            };
        }
        Commands::Mcp => {
            return if mcp::run_mcp_server().await.is_ok() {
                ExitCode::SUCCESS
            } else {
                eprintln!("MCP_RUNTIME_FAILED: install the Python AeroBrowse SDK");
                ExitCode::FAILURE
            }
        }
    };
    match result {
        Ok(value) => {
            println!("{}", json!({"success":true,"result":value}));
            ExitCode::SUCCESS
        }
        Err(code) => {
            println!(
                "{}",
                json!({"success":false,"error":{"code":code,"message":"Operation failed"}})
            );
            ExitCode::FAILURE
        }
    }
}

async fn markdown(url: &str, tokens: bool) -> Result<(), String> {
    let engine = TurboEngine::from_env().map_err(|error| error.to_string())?;
    let page = engine.fetch_markdown(url, tokens).await?;
    if page.needs_fidelity {
        return Err("FIDELITY_REQUIRED: use the isolated Python engine".into());
    }
    let mut stdout = io::stdout().lock();
    stdout
        .write_all(page.markdown.as_bytes())
        .and_then(|_| stdout.flush())
        .map_err(|_| "OUTPUT_ERROR")?;
    if let (Some(original), Some(extracted)) = (page.original_tokens, page.extracted_tokens) {
        eprintln!("cl100k_base original_tokens={original} extracted_tokens={extracted}");
    }
    Ok(())
}
