#!/usr/bin/env bash
set -euo pipefail
cd /mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed/rust_core
runtime=/home/kartik/aerobrowse-linux
out=/mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/memory-soak-20261212
export CARGO_HOME="$runtime/cargo-home" RUSTUP_HOME="$runtime/rustup-home" CARGO_TARGET_DIR="$runtime/target"
export PATH="$CARGO_HOME/bin:$PATH"
exec > "$out/rust-final.txt" 2>&1
cargo fmt --check
cargo clippy --locked --all-targets --all-features -- -D warnings
cargo test --locked
