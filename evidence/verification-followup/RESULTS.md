# Verification follow-up · December 16, 2026

## Windows milestone

All six requested Windows checks passed with zero skips in 2.29 seconds.
The [environment](windows/environment.json), [pytest log](windows/windows.txt)
and [JUnit](windows/windows.xml) identify the native Windows run against the
current checkout. No package was installed or upgraded.

The run covers the five Windows-specific tests skipped by the Linux gate
and the non-Linux host-network refusal check. The kernel denied excess memory
and child-process creation. Closing the session or aggregate Job Object
terminated the test worker and child. Fidelity rejected unsupported launch
before starting Playwright. This verifies these bounded contracts and does
not implement or prove Windows browser support.

The existing Python 3.12.10 environment uses pytest 9.1.1, psutil 7.2.2,
Playwright 1.62.0, tiktoken 0.12.0 and BeautifulSoup 4.14.3. It differs from
the prepared Linux environment. Pytest reported an unknown asyncio config
option, and an installed requests dependency warning appeared before the
test output. Both warnings are preserved. The tests did not require async
pytest fixtures or outgoing page requests. This was a targeted platform run.
The previous 699-pass Linux receipt and its seven skips remain historical.

## Opt-in MCP comparison milestone

The existing [comparison](mcp/comparison.json) passed in 66.87 seconds with
zero errors. All 12 workflows verified, six per runtime. Each summary uses
five runs after its recorded initial warmup, alternating execution order.
Every run verified navigation, snapshot, fill, click, evaluated JavaScript
state and explicit close. This closes the opt-in check skipped by the full
Linux suite. [JUnit](mcp/comparison.xml) and [hash verification](mcp/verification.json)
are preserved separately from the historical gate.

| Metric | Python median [minimum, maximum] ms | Native median [minimum, maximum] ms |
| --- | --- | --- |
| MCP initialization | 1588.781 [1528.648, 3050.335] | 11.052 [9.814, 12.852] |
| Owned form workflow | 4058.244 [3767.373, 4380.674] | 3562.930 [3251.626, 3736.804] |
| Complete server lifetime | 6174.858 [5868.483, 8105.446] | 3674.208 [3400.808, 3838.902] |

These are descriptive observations on one tiny form with forced Chromium,
fresh server/session and concurrency one. Implementations and metadata differ.
The benchmark did not profile the runtime limiter, so performance attribution
is inconclusive. The workflow median gap is smaller than the larger within-arm
range. No general-web, language-only speed or API-parity claim follows.
The SHA-256 of the existing native release binary is
`92f77bc5e777d81f734d05ca6f0784cb67a9555f1401f6a8e899279a070898f9`.

The registered CPU-overhead and process-role measurements remain pending.
Phase 5 has not started. No product, browser flag or isolation change.
