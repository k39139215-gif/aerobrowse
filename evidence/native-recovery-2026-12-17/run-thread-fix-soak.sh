#!/usr/bin/env bash
set -u

output=/var/tmp/aero-thread-fix-soak
driver_log=/var/tmp/aero-thread-fix-soak-driver.log
status_file=/var/tmp/aero-thread-fix-soak.status

if [[ -e "$output" ]]; then
  printf 'refusing to overwrite existing output: %s\n' "$output" >&2
  exit 2
fi
cd /mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed
export PYTHONPATH=.

set +e
sudo -n /home/kartik/aerobrowse-linux/venv/bin/python -m benchmarks.phase2.native_memory /var/tmp/aero-thread-fix-target/release/aerobrowse /home/kartik/aerobrowse-linux/ms-playwright/chromium-1255/chrome-linux64/chrome /mnt/c/Users/kartik/.codex/worktrees/aerobrowse-rust-continuation/aero-speed/evidence/native-recovery-2026-12-17/freeze-relevant-source.json "$output" --warmup 300 --seconds 1800 > "$driver_log" 2>&1
status=$?
printf '%s\n' "$status" > "$status_file"
exit "$status"
