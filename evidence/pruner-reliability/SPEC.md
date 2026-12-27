# Pruner parity and remaining reliability gates

Extend the existing implementation; no copied third-party source or new dependency.

Pruner input: bounded HTML plus optional base URL. Output: existing Markdown,
non-executable actions and tokenizer metrics, plus DOM-derived needs_fidelity.
Hidden/non-content subtrees must contribute neither actions nor descendant labels.
Resolve HTTP(S) hrefs against the supplied base and remove credentials/query/fragment.
Keep title behavior equal to Python. Detect explicit JS notices outside
script/style/template (noscript included); otherwise require a mount outside
noscript and fewer than 30 visible words. Detection and extraction share one parse.
Malformed/deep/oversized input retains current error codes and bounds. HTTP identity
encoding accepts ASCII case variants; other unsupported encodings still fail.
Both cores load tests/vectors/pruner_cases.json. Test existing fixes before changing
them; record pass-before items rather than inventing red regressions.

Reliability: exercise Chromium death during an outstanding action, unresponsive
worker kill/one-time slot release, CPU/memory/PID/queue bounds, 200 lifecycle cycles,
and malformed MCP frames using real subprocesses and owned endpoints. Existing
safe framing shutdown for unrecoverable/truncated streams is allowed; success or
continued processing of a desynchronized stream is not required.

Benchmark metadata must be explicit when Git is unavailable and must not depend
on the caller's cwd. Tests should run in an exported tree without Git. No guessed
revision. Extend the existing soak with 10-second RSS/thread/process/fd samples,
post-cleanup counts and a documented monotonic-growth detector. Full default is
1800 seconds; an explicit shortened mode must label its receipt and leave the
30-minute gate open. Resource-count drift, live or zombie descendants, request
errors and monotonic post-warmup growth fail the run. Samples are not peak memory.

## Cumulative CPU budget

Add an operator-configurable per-worker CPU-seconds budget (default 1800), separate
from the existing CPU rate cap and wall lifetime. Linux reads aggregate cgroup
cpu.stat so all Chromium descendants count. A bounded watchdog samples every
100 ms, kills the entire group on exhaustion and preserves WORKER_RESOURCE_LIMIT
for the owning request. Accounting failure fails closed. Teardown stops/joins the
watchdog before removing cgroups. The existing independent guardian handles parent
death. This is sampled enforcement with at most one sampling interval plus kernel
scheduling delay of overshoot, not an exact CPU-instruction limit. Unsupported
Fidelity platforms retain their existing refusal. Windows reads Job Object total
user plus kernel time and uses the same sampled watchdog; wall-clock allowance
in tests accounts for enclosing host-job throttling.

Aggregate OOM/PID counters are cumulative. Each new worker captures the pool
counters at admission and rejects increases; existing affected workers retire,
while replacement workers do not inherit old exhaustion as a permanent failure.

Diagnostics follow-up: use the existing broker CDP session as the network event
source; correlate by bounded request IDs and retain only redacted values. Preserve
console, tab/navigation/BFCache behavior. A failed iframe must not change pending
main-document state. Real browser and bounded-event tests precede acceptance.

Soak measurement scope: ten-second samples record active-load RSS/thread/process/fd
counts, while growth comparisons use equivalent post-cleanup states. RSS uses
minute minima, so the reported maximum is the cleanup-sample maximum, not a full
tree peak or a total over active-load samples. Interrupted runs remain raw-only.

Native broker encoding follow-up: the one-hop HTTP exchange must accept absent
Content-Encoding or any ASCII case of identity, returning the exact body with
the encoding header removed for CDP fulfillment. Other encodings continue to
return UNSUPPORTED_ENCODING before the body is forwarded. Exercise actual owned
loopback HTTP responses through NetworkPolicy::fulfill with a test-only narrow
CIDR allowlist; production destination policy and body limits stay unchanged.
