# Startup improvement and verification

The current base is 4798b0d. The candidate includes the uncommitted Rust
tokenizer warmup and native benchmark support, plus an experimental Python
import change. Each accepted change requires tests and output verification.
The pinned Obscura binary and existing oracles remain unchanged.

## Completion checklist

- [x] Frame the work and preserve the starting diff.
- [x] Review startup, benchmark, and gate setup in the main session under the current single-agent instruction.
- [x] Resolve the constructor import issue and add a regression.
- [x] Restore generated Linux fixtures with matching source hashes.
- [x] Complete the Linux Python, Rust, lint, format, and typing gates.
- [x] Measure before and after on common owned fixtures in alternating order.
- [x] Replay exact tokens, scores, input hashes, and native process cleanup.
- [ ] Complete the registered native memory observation.
- [x] Report measured differences and update progress.
- [x] Commit the startup and matrix checkpoint as `029184c`.
- [ ] Run the registered native memory observation.

## Review partition

The single-agent requirement applies to this continuation. Existing startup and
gate review artifacts were read directly, and benchmark behavior was checked
against the runner, scorer, focused tests, raw results, and independent replay.
No source review alone establishes a performance win.
