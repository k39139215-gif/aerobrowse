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

The original Windows full test command had platform isolation failures. The
experimental QuickJS tests require the Linux shared library and must be run
from the recorded WSL environment. The duplicate `test_matrix` collection
collision in repository-wide pytest was resolved in the December 23 follow-up
by renaming the experiment test module.

## December 23 follow-up

Rust now counts explicit HTML nodes and contiguous text from the source token
stream. The extraction tree still has its own node and depth checks. The source
count includes the document root and the nodes supplied by the input. Implied
shell tags, implied table row groups, and internal template fragments do not
contribute to it. The regression suite covers these cases, raw text, and both
node limits. This is fixture-backed compatibility. HTML5 tokenizer recovery can
still differ from Python's parser on other malformed input.

| Check | Result |
| --- | --- |
| Rust format, strict Clippy, and locked release build | Passed |
| Rust all-target tests | 35 passed, 1 deliberately ignored |
| Focused Python suite with a real Linux Rust worker | 57 passed |
| Static node counts | 21 of 21 matched |
| Strict static responses | 0 of 21 matched |
| Strict browser comparisons | 18 of 18 matched |
| Raw evidence | 78 process responses, 118 audited snapshots, 0 audit failures, 0 reported surviving descendants |

The strict comparison retains the tokenizer's library, version, and encoding
name. Python reported tiktoken 0.14.0 and Rust reported tiktoken-rs 0.12.1. Both
reported cl100k_base and identical original and Markdown token counts in all 21
static pairs. The only other changed field was the serialized output metric.
An audit of the archived raw pairs confirmed that its differences were fully
explained by the tokenizer metadata in the serialized response. Strict
equivalence still fails. The harness now records source metadata from the
inputs and fingerprints the configured Rust binary.

The raw replay is at `outputs/rust-source-nodes-strict-20261223` in the local
continuation workspace. It includes the source receipt, strict comparisons,
raw responses, and the field audit. The baseline's measured source digest is
`b183f6f8c4185142f3ae57f2219afe8ee5e0d9bd9d1a622de7a42aa3904792b5`.
Of its 79 audited files, 78 match commit `94c611c` after line-ending
normalization. The export's `aerobrowse/cdp_broker.py` differs. The baseline
directory has no Git metadata. The earlier replay's hardcoded `ebf35b7`
identifier does not identify this export.

The candidate's measured source digest is
`17ee1579f26e40ab835e52ee54a288cbf3dbef2455e9103aa8307904665ef575`.
The configured release binary SHA-256 is
`c364c6c49299332fa8becaf19a72709c5fe8790e4788c4b161eb421f599df8f1`.
The run used that binary with the candidate changes on base `dfcead2`.

No registered performance run was repeated in this follow-up. M4 remains
failed with 0 of 51 compliant cold cells.

## Full Python suite and test-process cleanup

The complete default pytest discovery was run under the portable Linux cgroup
launcher after resolving the duplicate test module name. It covered `tests/`
and `experiments/`. The run completed successfully with 771 tests, 764 passed,
7 skipped, 0 failures, and 0 errors. The JUnit receipt is retained in the
continuation output directory as `python-full-final.xml`.

The earlier `tests/` run exposed a worker leak at about 29 percent. Seventeen
destination-contract cases constructed default `TurboEngine` instances while
the Rust backend was available. Those tests intended to exercise Python but
did not enforce that backend, and did not close the engines. The accumulated
children tripped the 200-cycle and memory-gate cleanup checks. Tests now select
the Python backend explicitly where their assertions depend on it and close
test-owned engines. Static pruner-vector tests call the underlying signal
helper instead of creating an unused engine. The reliability and security
receipt tests write to pytest temporary directories. The tracked historical
leak and runtime receipts were verified identical to HEAD after the full run.

One intermediate `tests/`-only run had a single failure in native browser
recovery after an HTTP 503, reporting `CDP_BROKER_FAILED`. The complete default
suite subsequently passed that same test. No native-browser product change
was made for the non-reproduced failure.
