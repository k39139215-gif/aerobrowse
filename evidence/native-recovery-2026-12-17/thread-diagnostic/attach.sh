#!/usr/bin/env bash
set -euo pipefail
pid=467
expected=/var/tmp/aero-startup-20261219b/rust-target/release/aerobrowse
out=/var/tmp/aero-native-thread-diagnostic-4854c3e-r3
test "$(readlink /proc/$pid/exe)" = "$expected"
sha256sum "$expected" > "$out/strace-binary.sha256"
date -u +%FT%TZ > "$out/strace-started.txt"
args=()
for task in /proc/$pid/task/*; do
  args+=(-p "${task##*/}")
done
timeout --signal=INT 480 strace -k -ttt -e trace=clone,clone3 -o "$out/clone-trace.log" "${args[@]}"
