# M2 recovery amendment

This dated amendment preserves the original failed M2 report in `../m2/RESULTS.md`. It records a later run against the same registered compatibility fixtures and scorer. The recovered matrix result is not a rewrite of the historical 8/11 result.

## Result

The final recorded matrix run `m2-final-1797778056` passed all 11 registered cases. The run log records React, Vue, Angular and all eight SSR/CSR cases as passing. The independently recomputed scorer and tokenizer audit in `verification.json` passed with:

| Check | Result |
| --- | ---: |
| Cases and independent token audits | 11 / 11 |
| Required strings | 57 / 57 |
| Required actions | 36 / 36 |
| Table cells | 24 / 24 |
| Registered action states | 7 / 7 |
| Hidden-marker leaks | 0 / 51 |
| Routing transitions | 2 / 2 |
| Recorded network requests | 14 |
| Scorer and replay discrepancies | 0 |

The recovery summary records `GO_TO_M3`. The matrix retained the existing source and fixture hashes. It did not run M3 or M4.

## Changes included in the recovery checkpoint

The experimental QuickJS facade now supplies browser globals and DOM behavior observed as missing in the first matrix, including `performance`, `SVGElement`, `HTMLIFrameElement`, `document.activeElement`, input and select properties, `getRootNode()`, and selector lists. The bridge supplies monotonic time, and console errors preserve stack diagnostics. The arena inserts a bounded implicit `<head>`. The matrix runner reuses an existing isolation cgroup instead of attempting nested cgroup creation. A duplicate analyzer output key was removed. Focused regression tests cover these changes.

The focused suite was rerun from WSL on Linux and passed 9 tests in 1.23 s. Running it with Windows Python failed because the experiment loads a Linux shared object. That host-incompatible attempt is not counted as a product test failure. Ruff, formatting, and `node --check` passed in the recorded recovery checkpoint. The previous final matrix and independent replay were not rerun after the audit-path-only repair in this amendment.

## Limits and provenance

The matrix verifies registered fixture behavior. It does not establish general browser compatibility, production sandbox containment, resource ceilings, or the 200-cycle lifecycle criterion. Those registered M4 measurements remain unmeasured. No dependency or product path was changed in the recovery work.

The raw run receipts report WSL dates on December 20, 2026, while the Codex client date context for the continuation is December 14, 2026. The receipt timestamps and run directory are preserved without reinterpretation. The recovery summary has no Git revision (`revision_status: unavailable`), so this amendment does not claim the run was tied to a committed source revision.

The initial M2 failure, its NO-GO result, missing framework actions, API observations, and limitations remain available in the original report. The recovered matrix clears the registered compatibility gate and permits M3 to start. It does not clear the outstanding M4 requirements.
