# Startup improvement and verification

The current base is 4798b0d. The candidate includes the uncommitted Rust
tokenizer warmup and native benchmark support, plus an experimental Python
import change. Each accepted change requires tests and output verification.
The pinned Obscura binary and existing oracles remain unchanged.

## Completion checklist

- [x] Frame the work and preserve the starting diff.
- [ ] Fan out independent startup, benchmark, and gate reviews.
- [ ] Aggregate every review and resolve proved defects.
- [ ] Restore generated Linux fixtures with matching source hashes.
- [ ] Complete the Linux Python, Rust, lint, format, and typing gates.
- [ ] Measure before and after on common owned fixtures in alternating order.
- [ ] Replay exact tokens, scores, input hashes, and process cleanup.
- [ ] Complete the registered native memory observation.
- [ ] Report measured differences, update progress, and commit the milestone.

## Review partition

Three local reviewers independently inspect startup behavior, benchmark
correctness, and Linux verification setup. Each writes a separate review file.
The main agent owns source edits, all acceptance runs, and the final judgment.
No review result alone establishes a performance win.
