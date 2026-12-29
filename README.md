<div align="center">

# AeroBrowse

**The ultra-light AI web reader & isolated browser runtime.**

Fast Rust extraction for static and server-rendered pages.  
Isolated Linux Chromium (`Fidelity`) when JavaScript, sessions, or screenshots are required.

[![Release](https://img.shields.io/github/v/tag/k39139215-gif/aerobrowse?label=release&color=2563eb)](https://github.com/k39139215-gif/aerobrowse/releases)
[![License](https://img.shields.io/github/license/k39139215-gif/aerobrowse?color=16a34a)](LICENSE)
![Rust](https://img.shields.io/badge/Rust-Turbo_CLI-ea580c?logo=rust&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776ab?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-Ready-7c3aed)

[Quickstart](#quickstart) · [Benchmarks](#benchmarks) · [Architecture](#architecture) · [Security](#security) · [Docs](docs/FAQ.md)

</div>

---

## Why AeroBrowse?

Measured on **9,896 real public HTTPS URLs across 107 hosts** in WSL Ubuntu (host-paced, 600 launches, 475,880 verified PSS samples — **not** an offline localhost replay):

| Speed | Peak Memory | Clean Extraction | Stability |
| :---: | :---: | :---: | :---: |
| **6.04× – 6.95× faster** | **38× – 56× lower peak PSS** | **0.65% nav leakage** | **0 OOM kills** |
| `20.3 min` vs `124.4–137.2 min` | `73.49 MiB` vs `2,792–4,130 MiB` | vs `24.36%` Blood / `36.50%` Obscura | vs `4` OOMs on Obscura |

> **Honest scope:** This branch is actively hardened — read [AUDIT.md](AUDIT.md) and [ENGINEERING_REPORT.md](ENGINEERING_REPORT.md) for verified results and open release gates. Blood Browser and Obscura execute JavaScript on every page; AeroBrowse's `markdown` CLI uses bounded static extraction and reports `FIDELITY_REQUIRED` when JavaScript rendering is needed.

---

## Quickstart

### 1. Rust Turbo CLI (no Python, no Chromium needed)

```sh
cargo build --locked --release --manifest-path rust_core/Cargo.toml

# Fetch clean Markdown concurrently (default -j 4, accepts 1..=32)
rust_core/target/release/aerobrowse markdown -j 16 https://example.org/ https://example.com/

# Optional isolated PNG screenshot (Linux with delegated cgroup v2 + Bubblewrap)
rust_core/target/release/aerobrowse fetch https://example.org --screenshot page.png
rust_core/target/release/aerobrowse markdown https://example.org --screenshot mobile.png --viewport 390x844 --full-page
```

- Enforces AeroBrowse's SSRF/network policy (including `AEROBROWSE_ALLOW_NETWORKS`) on every destination and redirect.
- Returns `FIDELITY_REQUIRED` for JavaScript-dependent pages.
- Rejects binary/PDF responses cleanly instead of feeding garbage bytes to an LLM.
- Add `--tokens` to print token counts to stderr alongside per-URL indexes.

### 2. Python SDK

```sh
python -m pip install -e ".[dev]"
python -m playwright install --with-deps chromium
```

```python
from aerobrowse import AeroBrowser

with AeroBrowser(default_mode="auto") as browser:
    page = browser.fetch("https://example.com")
    if not page["success"]:
        print(page["error"]["code"])
    else:
        print(page["markdown"])
        print(page["original_tokens"], page["extracted_tokens"], page["tokenizer"])

    # Opt-in screenshot through isolated Chromium Fidelity (Linux)
    png = browser.screenshot("full.png", full_page=True)
```

#### Batch screenshots with the Python CLI or SDK

Run one isolated Chromium process for a sequence of URLs on Linux with delegated quotas.
Each URL uses a fresh browser context, page and network broker. Cookies, local storage,
and session storage start empty even for repeated visits to the same origin.

```sh
python -m aerobrowse.cli fetch --screenshot-dir shots -j 2 --viewport 1280x720 https://example.org/ https://example.com/
```

```python
from aerobrowse import AeroBrowser

report = AeroBrowser.screenshot_batch(
    ["https://example.org/", "https://example.com/"], "captures",
    viewport=(1280, 720), concurrency=2,
)
```

Use `-j` or `--concurrency` with `--screenshot-dir` to run 1 to 5 contexts at once.
The default is 1. A free slot starts the next URL. File names (`0001.png`,
`0002.png`, ...) and report entries follow input order even when pages finish
out of order. The first observed error stops the batch and closes the worker.
Files already written are kept and existing files are never overwritten.

Resource blocking is off by default. For screenshot batches, add
`--block-resources media,font,tracker` or pass `block_resources="media,font,tracker"`
to `screenshot_batch`. Choose any combination of these comma-separated names.

- `media` skips requests Chromium classifies as audio or video.
- `font` skips downloaded fonts. Fallback fonts can change text spacing and icons.
- `image` skips images, including maps and diagrams. Select it explicitly.
- `tracker` skips subresources on `google-analytics.com`, `googletagmanager.com`,
  `doubleclick.net`, `googlesyndication.com` and their subdomains. This small
  list can also affect scripts that a page needs.

Documents still go through normal network checks. Filtered runs add a
`blocked` object with batch-wide request counts by category. A request matching
both a resource type and a tracker host counts once under its resource type.
Keep blocking off for visual comparisons that need the page's original assets.

On Linux, screenshot batches prefer the matching Playwright Chromium Headless
Shell when installed, to reduce the number of threads per context. Otherwise
they use the regular isolated Chromium executable. The same resource limits
apply to the entire batch. Reduce concurrency if a worker reaches its quota.
Use `--full-page` or `full_page=True` for bounded full-page captures.
The report separates worker and browser startup (`boot_ms`) from each page's
`elapsed_ms`, including context creation, navigation, paint settling, context
cleanup and the file write. Concurrent timings overlap, so use wall time for
the batch total. The standalone Rust CLI retains its single-URL capture interface.

### 3. MCP Server

- Uses the supervised Python runtime or native Rust MCP entry point.
- Sensitive tools (`browser_evaluate`, `browser_cookies`, `browser_session_state`, `browser_authorization`) are **disabled by default** — set `AEROBROWSE_ENABLE_SENSITIVE_TOOLS=1` to opt in.
- Text search (`browser_find_text`) operates on the retained capture without invalidating pagination cursors or rotating live action IDs.
- See [AGENT_QUICKSTART.md](AGENT_QUICKSTART.md) for stdio MCP wiring and complete examples.

---

## Architecture

```mermaid
flowchart LR
    A["Agent / CLI / MCP"] --> B{"Mode"}
    B -->|"default: auto / turbo"| C["Rust Turbo Fast Path<br/>~17 MiB med PSS · 0 paint engine"]
    C -->|"Static HTML"| D["Clean Markdown<br/>+ Structured Actions"]
    C -->|"FIDELITY_REQUIRED<br/>or --screenshot"| E["Isolated Chromium Fidelity<br/>Bubblewrap · cgroup v2 · no direct net"]
    B -->|"fidelity"| E
    E --> F["Live DOM · Actions<br/>CDP Frame Auth · PNG"]
```

| Mode | Best For | Behavior & Limits |
| --- | --- | --- |
| **Turbo** | Docs, articles, blogs, SSR pages, bulk RAG | Ultra-fast HTTP retrieval & semantic extraction; static actions are informational (`executable: false`) |
| **Fidelity** | SPAs, forms, interactive workflows, screenshots | Isolated Linux Chromium with namespaces & delegated cgroup v2 (`NETWORK_ISOLATION_UNAVAILABLE` on Windows/macOS) |
| **Auto** | Mixed web workflows | Starts in Turbo and escalates on app-shell / JS-required signals without bypassing network policy |

---

## Benchmarks

### 10,000 Real Public HTTPS URLs (107 Hosts, 3-Way Host-Paced)

Each engine received the same **9,896 URLs** across 107 public HTTPS hosts (104 withheld after HTTP 403 restrictions), verified across **600 launches** and **475,880 PSS samples** with zero surviving processes, cgroups, or added TCP listeners.

| Metric | AeroBrowse (`aa5a4d5`) | Blood Browser `0.1.1` | Obscura `main` (`508d54e`) |
| --- | ---: | ---: | ---: |
| **CLI wall time** | **1,219.80 s** (`20.3 min`) | 7,465.12 s (`124.4 min`) | 8,234.59 s (`137.2 min`) |
| **Pages/sec** | **8.1128** | 1.3256 | 1.2018 |
| **Qualifying outputs/sec** | **7.7463** | 1.2834 | 1.1141 |
| **Median PSS** | **17.68 MiB** | 1,414.06 MiB | 661.71 MiB |
| **Peak PSS** | **73.49 MiB** | 2,792.18 MiB | 4,130.34 MiB |
| **Qualifying outputs** | 9,449 (`95.48%`) | **9,581** (`96.82%`) | 9,174 (`92.70%`) |
| **Nav shortcut leakage** *(8,614 matched)* | **0.65%** | 24.36% | 36.50% |
| **Hidden-text matches** *(1,144 eligible)* | 44.84% | **43.97%** | 100% |
| **OOM kills** | **0** | **0** | 4 |

> **PR #25 targeted follow-up (not a full 10k re-run):**  
> The frozen `aa5a4d5` binary suffered 444 errors, **415 (`93.47%`)** from two bugs fixed in PR #25 (`192.0.0.0/16` SSRF over-blocking and bounded `gzip`/`Brotli` decompression). In a targeted re-test of only those 444 failed URLs with merged PR #25 (`d200bdd`, `aerobrowse 0.3.0`), **375 recovered on the first attempt** (`126/126` `UNSUPPORTED_ENCODING`, `225/289` `BLOCKED_DESTINATION` + `64` clean `FIDELITY_REQUIRED` referrals, `15/15` `NETWORK_ERROR`, `8/8` `TIMEOUT`, `1/2` `HTTP_ERROR`), leaving **5 hard errors** (`139.11 s` CLI wall time, `10.47 MiB` med PSS, `68.54 MiB` peak PSS, `0` OOM kills).

### Screenshots & Visual Rendering (Honest Comparison)

On 5 live HTTPS pages at `1280×720`, **Blood Browser `0.1.1`** was fastest (`3.856 s`, `90.23 MiB` peak PSS, `5/5` visually complete) because it ships its own layout and paint engine. AeroBrowse's `--screenshot` option routes through **isolated Chromium Fidelity** (`28.615 s`, `612.00 MiB` peak PSS cold; `23.63 s` with warm browser reuse in PR #33), trading startup overhead for full Chromium fidelity and process isolation without bloating the Rust Turbo fast path.

<details>
<summary><b>More verified benchmarks (1,000-URL crawl, 933-page local corpus, 3-way binary size)</b></summary>

#### 1,000 Real Public HTTPS URLs (44 Hosts, Host-Paced)

| Metric | AeroBrowse (`44fe609`) | Blood Browser `0.1.1` |
| --- | ---: | ---: |
| Total wall time | **351.76 s** | 860.11 s |
| Output pages/sec | **2.772** | 1.146 |
| Median PSS | **11.49 MiB** | 218.81 MiB |
| Peak PSS | **25.79 MiB** | 754.88 MiB |
| Standalone nav shortcuts | **0** | 213 |
| JS heap-limit warnings | **0** | 29 |
| Connection failures / timeouts | **0 / 0** (`23` policy blocks) | 13 / 1 |

#### 933-Page Local Mixed Corpus & 1-CPU / 512 MiB Check

| Mode | Wall Time | Pages/s | PSS (median / peak) |
| --- | ---: | ---: | ---: |
| AeroBrowse default (`4` in flight) | **0.190 s** | **4,917.85** | **11.40 / 11.79 MiB** |
| AeroBrowse serial (`1` in flight) | **0.289 s** | **3,228.35** | **9.58 / 10.46 MiB** |
| Blood Browser `0.1.1` default (`4`) | 0.404 s | 2,308.21 | 32.72 / 33.60 MiB |
| Blood Browser `0.1.1` `-j 1` | 1.132 s | 823.94 | 19.57 / 20.01 MiB |
| 100 pages, `1 CPU / 512 MiB` AeroBrowse | **0.029 s** | **3,502.06** | **10.38 / 10.46 MiB** |
| 100 pages, `1 CPU / 512 MiB` Blood `0.1.1` | 0.099 s | 1,011.18 | 26.98 / 27.07 MiB |

#### Binary Size & Static Cold Latency

| Engine | Binary Size | Pooled Static Cold (21 runs) | Hidden-Marker Leaks |
| --- | ---: | ---: | ---: |
| **AeroBrowse (`76a8c66`)** | **26.46 MB** | **7.01 ms** | **0 / 23** |
| Blood Browser `0.1.1` | 26.86 MB | 11.27 ms | 0 / 43 |
| Obscura `main` (`508d54e`) | 128.09 MB (`240.53 MB` w/ worker) | 38.19 ms | 23 / 43 |

</details>

---

## Security

AeroBrowse is designed fail-closed for agent workloads:

- **SSRF & DNS pinning:** Validates destinations and redirects against special-use IPv4/IPv6 ranges with multi-address connect-time fallback and blocking DNS slots.
- **Process isolation (Fidelity):** Isolated Linux Chromium runs under Bubblewrap namespaces and delegated cgroup v2 memory/CPU/PID quotas with zero direct network interfaces.
- **WebSocket frame auth:** Uses CDP execution-context and frame identity checks so cross-origin iframes cannot impersonate the top-level page.
- **Safe defaults:** Sensitive MCP tools are disabled unless `AEROBROWSE_ENABLE_SENSITIVE_TOOLS=1` is explicitly set; bounded 4 MiB compressed and decompressed HTTP limits; binary/PDF responses rejected.

Read [SECURITY.md](SECURITY.md) for the complete security model and operational requirements.

---

<details>
<summary><b>Documentation Index & Development</b></summary>

- [Quickstart](AGENT_QUICKSTART.md): Python SDK, stdio MCP, and complete owned tasks.
- [FAQ](docs/FAQ.md): Platform support, action IDs, authentication, and token measurements.
- [Security model](SECURITY.md): Network restrictions, isolation, and operational requirements.
- [Engine capabilities](docs/ENGINE_PARITY.md): Python and native Rust support by operation.
- [Benchmarks](BENCHMARKS.md) & [agent evaluation](AGENT_EVALUATION.md): Reproducible measurements and limits.
- [Acceptance criteria](ACCEPTANCE.md), [audit](AUDIT.md), & [engineering report](ENGINEERING_REPORT.md).
- [Contributing](CONTRIBUTING.md) & [changelog](CHANGELOG.md).
- Discovery files: [llms.txt](llms.txt) & [llms-full.txt](llms-full.txt) (generated via `python scripts/build_discovery.py`).

For reproducible development, install `uv` and run `uv sync --locked --extra dev`.  
`uv.lock` records exact Python dependency resolutions.

</details>

---

<div align="center">

Built with **Rust**, **Python**, and **MCP**.  
Open source under the [MIT License](LICENSE).

</div>
