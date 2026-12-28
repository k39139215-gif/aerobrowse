#!/usr/bin/env bash
set -euo pipefail
root=/sys/fs/cgroup/aerobrowse-portable-check-$$
repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
# The launcher runs as root, but the worker always runs as uid 1000.
worker_home="$(getent passwd 1000 | cut -d: -f6)"
: "${worker_home:?Missing home for workload uid 1000}"
runtime="${AEROBROWSE_LINUX_RUNTIME:-$worker_home/aerobrowse-linux}"
cleanup() {
  status=$?
  if [[ -d "$root" ]]; then
    while IFS= read -r group; do
      if [[ -f "$group/cgroup.kill" && "$group" != "$root/driver" && "$group" != "$root" ]]; then
        printf '%s' 1 > "$group/cgroup.kill" 2>/dev/null || true
      fi
    done < <(find "$root" -depth -type d)
    sleep 0.2
    while IFS= read -r group; do
      rmdir "$group" 2>/dev/null || true
    done < <(find "$root" -depth -type d)
  fi
  exit "$status"
}
mkdir "$root"
printf '%s' '+cpu +memory +pids' > "$root/cgroup.subtree_control"
mkdir "$root/driver"
chown -R 1000:1000 "$root"
trap cleanup EXIT
cd "$repo"
if [[ "${1:-}" == "--" ]]; then
  shift
  command=("$@")
else
  command=("$runtime/venv/bin/python" -m pytest -q -p no:cacheprovider tests/test_portable_mcp.py "$@")
fi
bash -c 'echo $$ > "$1/driver/cgroup.procs"; shift; exec "$@"' _ "$root" \
setpriv --reuid 1000 --regid 1000 --init-groups env \
  HOME="$worker_home" \
  AEROBROWSE_CGROUP_ROOT="$root" \
  PLAYWRIGHT_BROWSERS_PATH="$runtime/ms-playwright" \
  AEROBROWSE_NATIVE_BINARY="$runtime/target/release/aerobrowse" \
  AEROBROWSE_NATIVE_REQUIRED=1 \
  AEROBROWSE_SESSION_TASKS=256 \
  AEROBROWSE_RUST_TURBO_BINARY="${AEROBROWSE_RUST_TURBO_BINARY:-$runtime/aero-speed-rust-target/release/aerobrowse}" \
  "${command[@]}"
