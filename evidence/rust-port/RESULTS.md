# Rust port continuation results · December 22, 2026

## Scope

This phase continues the Rust static retrieval path and keeps the registered
M4 criteria unchanged. The Rust binary is used by the Turbo bridge when
`AEROBROWSE_RUST_TURBO_BINARY` points to the release build.

## Changes

- Removed the repeated candidate-list scan used to assign static action IDs.
  IDs now come from one ordered pass and remain dense starting at 1.
- Counted source-fragment nodes for the Rust quality metric while retaining
  document parsing for title, signals, landmarks, and rendering.
- Added regression coverage for dense action IDs.

## Checks

- Python focused suite: **43 passed, 2 skipped**.
- Rust formatting, Clippy with `-D warnings`, and tests: **33 passed, 1
  ignored**.
- Rust release build: **passed**.
- Ignored Rust phase profile: tokenizer **109.49 ms**, parse **0.16 ms**,
  walk **0.02 ms**, tables **0.03 ms**, static signals **0.11 ms**.
- Source inventory: **5,921 Rust lines**, **8,010 Python lines**, **39.96%
  Rust** across tracked `.rs`, `.py`, and `.js` source lines.

## Compatibility replay

The 21-static and 18-browser replay completed with 78 raw responses and no
audit failures. The registered equivalence result remains **failed** with 21
static differences. The remaining differences are metadata-level tokenizer
backend labels and quality node counts. Markdown, actions, tables, titles,
landmarks, language regions, and token values remained equivalent in the
collected differences.

## M4 status

M4 remains **failed**. This phase did not relax latency, memory, sampling, or
thread-stability criteria. The prior M4 result still reports 0/51 cold cells
under 300 ms and three Angular cells over 100 MiB PSS.

## Could not run

The Windows full test command still has the existing platform isolation
failures. The experimental QuickJS tests require the Linux shared library and
must be run from the recorded WSL environment. A repository-wide pytest run
also has an existing duplicate `test_matrix` module collection collision.
