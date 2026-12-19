#!/usr/bin/env bash
set -euo pipefail
rm -rf /var/tmp/aero-thread-fix-source
mkdir -p /var/tmp/aero-thread-fix-source
tar -C /mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed --exclude=.git --exclude=rust_core/target -cf - . | tar -C /var/tmp/aero-thread-fix-source -xf -
find /var/tmp/aero-thread-fix-source -type f | wc -l
