# Cancellation-safe session-manager shutdown

Scope: one reliability slice, extending the existing process supervisor and
prepared-worker pool. No external implementation or third-party code is used.

## Contract

- Input: `await SessionManager.close_all()`, including concurrent calls and
  cancellation of any caller while active or prepared workers are terminating.
- Output: normal return only after all owned workers and guardians have exited,
  their temporary resources are cleaned, and the aggregate pool has closed.
- The first call marks the manager closed immediately, prohibiting new sessions.
  All calls share one manager-owned shutdown task.
- Caller cancellation propagates to that caller but never cancels the shared
  cleanup. A later caller can await the same completion. No slot or pool is
  released early just because a waiting caller was cancelled.
- Failure: existing cleanup errors propagate. A failed shutdown remains failed
  on later calls and never becomes an apparent success or releases an unverified
  pool. Existing fail-closed worker termination bounds remain unchanged.
- Bounds: at most one shutdown task per manager. Existing admission, queue,
  lifetime, process, memory and network restrictions are unchanged.

## Verification

First reproduce the prepared-worker cancellation race with a real process and a
test-only gate around its real termination. Cancel two shutdown waiters, then
verify another waiter remains pending and the pool remains open until the gate
is released. Verify process exit, temporary-directory removal, no retained
workers/tasks, idempotent subsequent shutdown, and refusal to reopen.
Repeat for active workers. Inject an explicit termination failure and verify
repeat callers see failure without pool closure. Run existing crash/timeout,
prepared-worker, concurrency and lifecycle tests, plus required Python/Rust checks.

No speed or memory improvement is claimed. Before/after evidence is the same
deterministic correctness regression on this machine.
