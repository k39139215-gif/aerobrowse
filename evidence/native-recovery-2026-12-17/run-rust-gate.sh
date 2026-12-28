#!/usr/bin/env bash
set -euo pipefail
export REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
export PATH="$HOME"/aerobrowse-linux/cargo-home/bin:/usr/bin:/bin
export CARGO_HOME="$HOME"/aerobrowse-linux/cargo-home
export RUSTUP_HOME="$HOME"/aerobrowse-linux/rustup-home
cd "$REPO_ROOT"/rust_core
cargo fmt --check
cargo clippy --locked --all-targets --all-features -- -D warnings
cargo test --locked
