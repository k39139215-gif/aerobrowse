# Obscura source and architecture review · December 17, 2026

The user's latest instruction authorizes this review. Official repository
`h4ckf0r0day/obscura` was read at commit
`d72fb83335a206f74f59b50677bbd98b768c837a`. Its root LICENSE is Apache-2.0,
with Git blob `b09cd7856d58590578ee1a4f3ad45d1310a97f87`. The release API returned
v0.2.9 as the latest published release, dated December 10, 2026. Benchmarking
retains the previously hashed v0.2.9 binaries so earlier measurements remain
comparable. The inspected development source and released binary are separate
provenance records.

Inspected files include the official `docs/Architecture-overview.md`,
`crates/obscura-browser/src/idle_deadline.rs` and
`crates/obscura-browser/src/lifecycle.rs`. Their Git blobs are respectively
`3445c08e3add24fae7079ad314f9246348c98e11`,
`46d16704fc71b46fdda8ca25b4e04f53381376a8` and
`ca668f93070f40e639790b3262b99db7cbfe38a7`.

The architecture document describes an in-process DOM with V8 via deno_core,
separate network and shared SSRF policy crates, retained layout and one native
boundary for DOM operations. Its documented navigation lifecycle distinguishes
load and DOMContentLoaded from network-idle waits. The lifecycle source exposes
those distinct readiness modes. The idle-deadline source polls pending work
and retains an absolute timeout, with separate macOS timer handling. These are
source observations and supply no performance result for AeroBrowse.

The useful comparisons for AeroBrowse are the cost of Python startup versus
the Rust entry point, repeated work across extraction boundaries, native
tokenizer initialization, explicit readiness and reuse within persistent sessions.
An embedded V8 runtime has a different process and compatibility cost from the
current isolated Chromium backend. Changing that backend requires its own
acceptance evidence. Shortening readiness or dropping isolation does not prove
an equivalent speed improvement.

The native table repair uses AeroBrowse's existing Python semantic contract and
new independent assertions. No Obscura source code was copied or translated,
and no dependency was added by this review. Later implementation reuse must
retain its source revision, Apache licence and required notices explicitly.
