# Phase 5 feasibility design · December 16, 2026

This is an isolated experiment for an AeroBrowse-owned document engine.
The user authorized the next phase after the verification follow-up.
Existing product modules, modes, browser flags, lockfiles and regular test
paths remain unchanged. The spike lives under `experiments/engine_spike`.
There is no claim that a small DOM facade implements a browser.

## Document and memory model

Use an arena of nodes with stable integer identities, parent links, ordered
children, tag names, attributes and text. Python's standard HTML parser
tokenizes owned fixture responses. The arena serializer escapes text and
attributes and preserves hidden attributes and script/template boundaries.
It is initially a bounded subset of HTML tree construction, with node and
depth limits inherited from AeroBrowse's policy. Malformed HTML recovery,
CSS layout and paint are outside M1. Missing behavior remains visible.

M1 serializes this tree into the existing extractor for the registered
scorer. This reuses AeroBrowse's own hidden filtering, action semantics,
table model and exact tokenizer. A passing M1 does not establish an
independent replacement for those components. No estimated tokens or
pickle-loading cache is permitted.

## JavaScript binding

Compare QuickJS 2026-06-04 with the locally installed V8/Node option before
selecting an embedding. Candidate observations cover startup, runtime
binary footprint and idle PSS only. Full host and shared-library bytes
must be stated alongside versions. Different embedding hosts limit any
engine-only conclusion. Select with a written reason after observations.
No ECMAScript feature may be disabled to improve a measurement.

Use a narrow host bridge with JSON messages for fragment parsing, URL
resolution and network requests. Page code receives the DOM facade and
standard ECMAScript built-ins. It receives no filesystem, process, socket,
package loader, `require`, or engine std/os bindings. DOM objects wrap
arena identities. Document mutation updates the same arena. Record
unsupported property accesses, calls and script exceptions with fixture,
phase and stack. Unknown APIs must not silently succeed as no-ops.

## Event loop

Drain engine promise jobs between tasks. Timers use a bounded queue, real
monotonic deadlines and cancellation identities. Dispatch events through
registered listeners and event properties with target and preventDefault.
The total navigation deadline and task limits prevent unbounded fixture
loops. Unsupported scheduling APIs produce diagnostics. Pending jobs and
timers are discarded on close. A context owns all node wrappers and is
released before the next open.

## Network path and containment

Navigation, external scripts and minimal fetch use existing SafeTransport
and NetworkPolicy. Preserve validation of every destination and redirect,
DNS-pinned addresses, response limits, verified TLS and explicit errors.
No transport is exposed through the JavaScript engine's optional modules.
Use only owned loopback fixtures with a narrow explicit network exception.
SSRF tests must demonstrate default blocking and a blocked redirect from
an allowed origin. A positive test must prove the owned server saw the
expected request. Host-level policy tests also exercise DNS revalidation
and address pinning.

The experiment is not a production sandbox against a compromised native
engine. Execute through the existing resource wrapper, with only owned
test code. Do not mount an unrestricted browser profile or relax any
existing runtime boundary. A native embedding's lack of socket APIs alone
is not OS-level containment proof.

## Public checks and milestone scope

The agreed seams follow the master plan. Tests call parse/serialize and
the experimental fetch/snapshot/action API, use the existing fixture truth
and scorer, and observe network outcomes and lifecycle counts externally.
Write and run each focused failing check before its implementation.

M1 covers static forms, tables and routing SSR payloads, including full
table-cell and action-state scoring. JavaScript-delivered lazy content is
evaluated at M2 even for the fixture named lazy-ssr. Frames and shadow roots
are evaluated at M3, as required by the master plan. M2 runs all eleven
compatibility targets below, including the unmodified framework bundles.
Fixture source, build outputs, ground truth and scorer are never adapted
to the spike. No competitor or browser implementation source is read.

The public standards and documentation used for this design are identified
with retrieval hashes in [documentation.json](documentation.json).
