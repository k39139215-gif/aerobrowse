#!/usr/bin/env bash
set -euo pipefail
export REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
rm -rf /var/tmp/aero-thread-fix-source
mkdir -p /var/tmp/aero-thread-fix-source
tar -C "$REPO_ROOT" --exclude=.git --exclude=rust_core/target -cf - . | tar -C /var/tmp/aero-thread-fix-source -xf -
find /var/tmp/aero-thread-fix-source -type f | wc -l
