# Persistent Rust Turbo session

## Change

The Rust CLI now has a persistent Turbo session. It reads one bounded JSON
request per line and returns one JSON result per line. One Rust process can
serve repeated HTTP fetches.

Each request still parses and validates the URL, resolves DNS, and rejects any
destination outside the public address policy. The client pool is keyed by
hostname and the sorted, deduplicated socket address set, including ports. It
holds at most 16 clients. Reuse therefore keeps the same validated route and
lets reqwest reuse its TLS state and HTTP connections. No serialized or pickle
cache was added.

Tokenizer prewarming starts once at session startup. Real extraction continues
to use the exact tokenizer and returns TOKENIZER_ERROR if initialization fails.
The opt-in AEROBROWSE_STAGE_TIMING diagnostic emits bounded stage timings to
stderr and redacts URL and response data.

The Python SDK still constructs its Python TurboEngine by default. The new
session is available through the Rust executable's turbo-session command.

## Validation

- cargo fmt --check passed.
- cargo clippy --locked --all-targets --all-features -- -D warnings passed.
- cargo test --locked passed 32 tests, with one explicitly ignored profiling test.
- The owned delayed-response test held response headers for 50 ms, measured at
  least 40 ms in that stage, confirmed timing JSON omitted fixture URL and body
  values, and retained the private-address block in production URL validation.
- A five-request Rust CLI smoke run returned four successful public fetches and
  rejected the loopback request with BLOCKED_DESTINATION.
- The final Linux release executable SHA-256 was
  a80c124542172511204665440a474ed7057125a1a271c7698884effb5fd22799.

## Repeated-request measurement

Three alternating rounds ran five one-shot Rust processes and one persistent
Rust process per round. Each request used https://example.com and returned the
same 577-byte response. All 30 fetches succeeded. The timing hook was enabled
for every observation. Its fetch boundary excludes process launch and the
session's JSON input/output handling. This measures Rust fetch work, including
DNS, client setup, request wait, body read, extraction and tokenization.

| Rust path | Samples | Median | Minimum–maximum |
| --- | ---: | ---: | ---: |
| New process for each fetch | 15 | 110.623 ms | 97.052–131.478 ms |
| First fetch in persistent process | 3 | 104.577 ms | 91.700–132.869 ms |
| Later fetches in persistent process | 12 | 18.146 ms | 15.770–29.593 ms |

The one-shot and persistent warm ranges do not overlap. Their median gap is
92.477 ms, larger than the one-shot range width of 34.426 ms. The warm client
construction stage had a 0.003 ms median. DNS remained fresh on each request
and had a 9.095 ms median. The data supports faster repeated fetches in this
session for this workload.

The full stage records are in [rounds.jsonl](rounds.jsonl). This was a small
public-page microbenchmark with timing instrumentation enabled. It did not use
the registered 21-page Obscura head-to-head workload, and it does not establish
a general comparison with Obscura. Full Rust gates and the single-route smoke
check passed. The Python SDK has not been routed through this persistent Rust
session, and Rust/Python fixture equivalence was not measured in this change.

## Later local fixture comparisons

These historical WSL Ubuntu runs measured different workloads. Neither supports
a general claim about browser speed or JavaScript coverage.

### Turbo session and Obscura (December 25, 2026)

The [head-to-head runner](../../benchmarks/head_to_head/runner.py) rotated
both engines over 21 local fixtures for three rounds (126 cells). Each cell
started a fresh process for one cold request and reused it for 20 warm requests.
Cold time included startup and the first result, including Obscura's MCP
handshake. Warm time is the median of the 63 per-cell medians for each engine.

| Engine | Cold median | Warm median | Median sampled peak process-tree PSS | Required strings found | Exclusions passed |
| --- | ---: | ---: | ---: | ---: | ---: |
| R, Rust `turbo-session` (`e456212`) | 12.96 ms | 1.33 ms | 16.02 MiB | 2,520/5,418 | 6,111/6,111 |
| D, Obscura 0.2.9 default | 28.76 ms | 12.19 ms | 36.91 MiB | 4,914/5,418 | 3,150/6,111 |

Rust returned fewer required strings. An independent 63-cell Rust repeat
measured 14.31 ms cold, 1.63 ms warm and 16.13 MiB median peak PSS.

### Markdown invoice and Blood Browser (December 26, 2026)

Both CLIs ran `markdown` seven times each against the same 246-byte local HTTP
`static_invoice` fixture with warm filesystem caches. Timing ran from process
launch through output and exit. Linux `wait4` supplied per-process peak RSS.

| CLI | Cold median | Median peak RSS | Reversed-order repeat, cold median |
| --- | ---: | ---: | ---: |
| AeroBrowse (`ecf17b9`) | 4.104991 ms | 9,836 KiB (9.6 MiB) | 4.970577 ms |
| Blood Browser 0.1.1 | 8.471863 ms | 13,320 KiB (13.0 MiB) | 8.582481 ms |

Both CLIs returned all four required strings without prohibited markers in
every invoice run. These RSS values are separate from the Turbo PSS samples.
