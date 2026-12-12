# Shutdown reliability results

Date: 12 December 2026, India time. Base snapshot:
`6b78fac998881df566e6a0a2a844bf3335933123`. Existing uncommitted native-launcher,
benchmark and documentation work was preserved and excluded from this slice's commit.

## Orientation and scope

Read the current README, changelog, audit, engineering report, benchmark guidance,
feature receipts, Git history and relevant source/tests before implementation.
Confirmed lazy imports, prepared workers, single-parse Python fetch/SPA handling,
hidden-node removal, offline checksum-verified tokenizers, native NetworkPolicy,
Rust pruning and the newer portable/socket features. Rust still returns string
errors in many APIs; complete typed-error parity is not assumed. Historical audit
and engineering statements are now explicitly distinguished from newer evidence.

Completed one reliability correction. `close_all()` now keeps one shared shutdown
task; cancelling a waiting caller cannot abandon prepared-worker termination.
Concurrent/subsequent calls await the same result. Cleanup failures remain visible
and the pool is never closed before verified worker cleanup. The production change
adds 13 lines and retains the existing shutdown/termination sequence. No new
dependency, copied code, default limit change or weakened assertion was introduced.

## Before and after on the same machine

- `shutdown-before.xml`: 2 failed, 1 passed. Prepared-worker cancellation let the
  next call reach pool closure early; injected termination failure changed to a
  different error on the next call. Active-worker cancellation already passed.
- `shutdown-after.xml`: 12 passed, including all three new cases plus existing
  lifecycle and prepared-worker tests. Real process exit, temporary-directory
  removal, failure retention and repeated cancellation were checked.
- `shutdown-windows.xml`: 11 passed, 1 Linux guardian-only skip, using the same
  shutdown/lifecycle/prepared-worker tests on Windows.

These are correctness measurements. No before/after speed or memory improvement
was measured or claimed. Test-only gates delay real worker termination to expose
the race deterministically; production termination deadlines are unchanged.

## Required checks and wider regression coverage

| Receipt | Outcome |
| --- | --- |
| ruff-check.txt | Full configured Python/test/agent-example scope passed |
| ruff-format.txt | 98 files already formatted |
| mypy.txt | 23 source files passed, with check-untyped-defs |
| cargo-fmt.txt | cargo fmt --check passed (empty output, exit 0) |
| cargo-clippy.txt | Locked all-targets/all-features Clippy with -D warnings passed |
| cargo-test.txt | cargo test --locked: 18 passed |
| python-nonbrowser.xml | 308 passed, 2 environment failures, 6 explained platform skips |
| security-nonbrowser.xml | 34 passed; collected separately because security tests import their own conftest |
| runtime-and-rerun.xml | 35 passed, 2 Windows-only skips; includes both corrected-environment reruns and live crash/quota checks |

Counts overlap and must not be added as unique coverage. The two initial broad
suite failures were `git rev-parse HEAD` failures inside extraction-quality and
shared-load receipts: WSL Git could not resolve the Windows-format `.git` link.
Both passed with explicit, invocation-scoped `GIT_DIR`/`GIT_WORK_TREE` and
`safe.directory` configuration. Neither source assertions nor Git files were
changed to address this environment issue. The failed receipt is preserved.
Raw pytest tracebacks contain trailing whitespace and Cargo output has a final
blank line; those tool receipts are retained verbatim. The source/documentation
diff passes whitespace checks with raw XML/Cargo receipts excluded.

Live Linux coverage included browser and renderer process death, worker crash and
replacement, request timeout, cancellation, parent-death guardian cleanup,
delegated quotas, resource exhaustion and the configured MCP navigation/fill/close
flow. Existing non-browser coverage includes extraction, hidden content, tokenizers,
transport/network policy, session ownership and protocol/queue bounds.

## Reproduction

Use the checkout's `scripts/run-portable-linux.sh` under WSL root; it creates a
temporary delegated cgroup and drops to uid/gid 1000 before tests. This helper
also selects portable MCP tests unless deselected. This slice used:

```text
tests/runtime/test_shutdown_cancellation.py -k shutdown
tests/runtime/test_shutdown_cancellation.py tests/runtime/test_worker_lifecycle.py tests/test_prepared_sessions.py -k 'not portable_state_files'
tests --ignore=tests/security -m 'not browser'
tests/security -m 'not browser'
tests/test_extraction_quality.py tests/test_shared_load.py tests/runtime/test_crash_recovery.py tests/runtime/test_resource_limits.py -k 'not portable_state_files'
```

For the last command only, WSL Git was pointed to the actual worktree Git directory
under `AeroBrowse Handoff/aerobrowse/.git/worktrees/aero-speed1`, with the restored
worktree as `GIT_WORK_TREE`. Each invocation wrote its own named JUnit receipt.

## Limits and next work

No hosted CI, macOS run, full framework/browser compatibility matrix, 30-minute
soak, or new speed/memory benchmark was run for this slice. No release-readiness
claim follows from these checks. Worker guardians remain the process-death boundary;
the shared asyncio task covers caller cancellation while the event loop runs.
After a terminal cleanup failure, create no new sessions on that manager; the
failure remains explicit and operator-level recovery may be necessary.

Next session should assess the remaining reliability gates before moving to the
requested compatibility slice. Typed Rust errors/shared-vector parity and the
broader feature backlog remain separate work. No push, merge or deployment.
