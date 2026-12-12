# Worker reliability regressions

12 December 2026, India time; extends c351a9b cancellation-safe shared shutdown.
No default isolation, network or memory/task bounds were relaxed.

## Confirmed behavior and corrections

- Crash/stuck tests passed before implementation: Chromium killed during a blocking
  click fails safely; close reaps every captured descendant, cgroup and temporary
  directory; replacement sessions work. SIGSTOP causes bounded hard termination,
  one-time capacity release and a usable replacement.
- Existing memory/PID/rate/queue controls were retained. Whole-cgroup OOM returned
  WORKER_CRASHED instead of WORKER_RESOURCE_LIMIT (worker-oom-before.xml); both
  child and whole-group OOM now preserve the resource error.
- Pool counters are cumulative. Replacement sessions inherited earlier OOM events
  and failed permanently (oom-recovery-before.xml: 2 failures). New workers capture
  the pool counters at construction and reject subsequent increases; exhausted
  existing workers still retire. quota-recovery-final.xml: 46 passed, 2 Windows skips.
- ResourceLimits.cpu_seconds adds a cumulative CPU allowance (default 1800,
  finite positive maximum 86400), separate from rate and wall lifetime. The worker
  watchdog reads Linux aggregate cgroup usage or Windows Job Object user/kernel
  totals every 100 ms and kills the whole group on exhaustion. Missing accounting
  fails closed. Shutdown signals and joins the watchdog before releasing resources.
- CPU exhaustion during startup previously surfaced as a protocol error; its new
  failing-first regression now gets WORKER_RESOURCE_LIMIT.
- Malformed real stdio requests, oversized arrays/frames, nested/wrongly typed JSON,
  partial/truncated frames and recovery are table-tested. mcp-adversarial.xml:
  66 passed, no server crash. Existing transport needed no implementation change.

## Measurement and platform limits

CPU sampling has one interval plus scheduling/kernel termination latency of possible
overshoot. It is not an exact instruction budget. Windows' busy-child diagnostic
recorded 2.03125 CPU seconds at termination; host throttling made that about eight
wall seconds. The original eight-second test wait was too tight; the regression
uses a 30-second bound without changing the two-CPU-second limit. windows-runtime.xml:
12 passed, 7 Linux-only skips. Windows browser isolation still fails closed.

The 200-cycle test uses actual workers after three warmups and requires identical
thread/process/fd counts plus zero descendants and released slots. See leak-200.json
and python-final.xml. These are lifecycle observations, not a memory speedup claim.
The separate browser soak is required for the sustained browser-load gate.

The independent guardian handles parent death. Watchdog cleanup failures retain
capacity and an explicit failure; no new session is admitted by pretending cleanup
succeeded. macOS and hosted CI were not executed in this session.
