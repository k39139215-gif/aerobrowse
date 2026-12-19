#!/usr/bin/env bash
set -euo pipefail
export PATH=/home/kartik/aerobrowse-linux/cargo-home/bin:/usr/bin:/bin
export CARGO_HOME=/home/kartik/aerobrowse-linux/cargo-home
export RUSTUP_HOME=/home/kartik/aerobrowse-linux/rustup-home
export CARGO_TARGET_DIR=/var/tmp/aero-thread-fix-target
cd /mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed/rust_core
cargo build --locked --release
