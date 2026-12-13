# Pre-existing issues outside Phase 3

The [Phase 1 report](agent-views/RESULTS.md#other-diagnostics-and-limits)
recorded these diagnostics before the cold-start work. These are historical
counts. Phase 3 left the affected files and environment alone.

| Scope | Earlier observation | Impact on verification |
| --- | --- | --- |
| Repository-wide Ruff | 22 findings outside the successful validation run | A green project lint check covers only the paths in the [saved gate](head-to-head/validate.sh). |
| Benchmark formatting | 8 top-level benchmark files needed formatting | A scoped format check leaves those files unchecked. |
| Broader benchmark mypy | 17 errors in 5 other benchmark files | The saved gate checks 11 benchmark files separately from the product. |
| Windows system pytest | Collection resolved a different installed package | The prepared WSL venv and the source checkout supply the validation environment. |

The original comparison also recorded a held-out article-ad exclusion failure.
The [origin-specific amendment](ad-frames/RESULTS.md) preserves that history.
A visible same-origin frame can legitimately contain the sponsor text. The
original scoring rule and measurements remain intact. Native Rust MCP still
lacks the Python agent views documented in [Phase 1](agent-views/RESULTS.md).

See the [Phase 3 report](cold-start/RESULTS.md) for this run's gate outcome.
New test failures are tracked there separately from these earlier observations.
