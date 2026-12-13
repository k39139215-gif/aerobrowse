# Agent views · December 13, 2026

**STOPPED at 2a9627f.** Ruff 0.17.6 reported [one B023 finding](checkpoint-2a9627f/static.txt)
at aerobrowse/views.py line 130 in both the checkout and Linux export. The
callback used to fit a partial batch reads the loop variable count. The
current search invokes it synchronously. Tests showed no incorrect batch,
but the lint gate failed. Bind the starting count explicitly or move the
search outside the loop on resumption. Rerun Phase 1 before Phase 2.

The supervised Python SDK and Python MCP can page Markdown and compact
actions under a canonical JSON budget, continue with a single-use cursor,
and compute replacement spans against one retained capture. They mark page
data untrusted and use the bundled tokenizer. A failed measurement returns a
safe error. Native Rust MCP has no budget, cursor or diff API.

## Checks

| Check | Result |
| --- | --- |
| [Focused SDK, live Chromium, stdio and MCP](checkpoint-2a9627f/probes-after.xml) | 17 passed |
| [Complete WSL pytest](checkpoint-2a9627f/python.xml) | 671 passed, 7 skipped, 0 failed, 0 errors in 1,249.30 seconds |
| [Worker lifecycle](checkpoint-2a9627f/leak-200.json) | 200/200 samples had 2 threads, 17 fds, 0 descendants |
| Ruff check | 1 error, B023 |
| Ruff format --check | 123 formatted files. A first separate invocation could not write the root-owned cache. The no-cache run passed. |
| mypy | 24 product files and 11 benchmark files passed in separate invocations |
| [Cargo fmt, locked all-target all-feature Clippy with warnings denied, locked tests](checkpoint-2a9627f/rust.txt) | Passed, 22 tests, 0 failures |
| Discovery, Git whitespace | Generated docs matched. Whitespace checks passed for code and authored docs. Git warned about Windows line ending conversion. |

The [validation script](../head-to-head/validate.sh) ran the three jobs in
a disposable Linux copy with the existing WSL venv and native binary. The
static job stopped on lint. Formatting and both mypy commands ran separately
on the same source. The Linux copy reused the installed fixture node_modules.
All 1,201 exported files matched SHA-256 before execution. Afterwards only
the regenerated namespace, private tmpfs and lifecycle JSON differed. Those
copies are archived here. The original checkout still matched all 1,201 hashes.
The [source hash](checkpoint-2a9627f/provenance.json) covers 73 files.

Git flagged whitespace in three raw JUnit failure traces and the Rust log's
final blank line. All 16 raw receipts were checked byte for byte against
the run directory and retained verbatim.

The seven skips cover five Windows checks, the opt-in MCP runtime comparison
and one platform-specific host network refusal check. Hosted CI and macOS
were unavailable. The stand-alone full versus paged token experiment and
Phases 2–5 were not run after this stop. No new dependency or soak claim.

## Regression record

The first seven XML files below came from the previous session. Counts overlap.

| Receipt | Observed result |
| --- | --- |
| [SDK before](checkpoint-2a9627f/before.xml) | 4 failures. Three unsupported budget parameters and one worker operation error. |
| [Live before](checkpoint-2a9627f/live-before.xml) | 2 failures. Unsupported SDK parameter and unstructured MCP response. |
| [First implementation](checkpoint-2a9627f/first.xml) | 3 passes, 3 missing cursor failures. Test pages were enlarged to require paging. |
| [Tokenizer](checkpoint-2a9627f/token-failure-before.xml) | 6 passes, 1 uncaught parent measurement error. |
| [Options](checkpoint-2a9627f/options-before.xml) | 6 passes, 2 failures. Wrong error for invalid options and missing capability metadata. |
| [Focused](checkpoint-2a9627f/focused.xml) | 26 passed. |
| [Limits](checkpoint-2a9627f/limits.xml) | 15 passed. |
| [New regressions](checkpoint-2a9627f/probes-before.xml) | 2 failures. Rejected navigation cleared the URL and an oversized first label triggered a 256-action probe. Both passed after the fixes. |
