# Browser footprint analysis · December 16, 2026

Phase 4 completed the existing-data analysis. The December 13 Fidelity archive
contains 63 complete peak trees across 21 pages and three rounds. Every tree
has 15 processes, with a median peak sum of 575.871094 MiB and a range of
556.272461–899.517578 MiB. Replaying all 945 member readings reproduces every
peak sum exactly. All 27 original comparison files passed their saved hashes.

[Per-process breakdown and all cells](BREAKDOWN.md) ·
[945 process readings](processes.csv) · [63 cell summaries](cells.csv) ·
[Computed analysis](analysis.json) · [Independent verification](verification.json)

## What the archive establishes

The original [raw stream](../head-to-head/results.jsonl.gz) records PID, creation
time, PSS and RSS for each member of the largest complete tree observation
in each cell. It also records sampling counters. It does not retain every
individual sample. Fidelity recorded 4,731 observations with zero incomplete
reads. This analysis recomputes the 63 retained peaks from their member lists.

I selected the actual median tree, forms-ssr round 2 at JSONL line 127. Its
peak occurred at request index 20, the final warm request. This makes its
15-member table a coherent observed tree. It avoids adding independent
per-process medians from different runs. The [breakdown](BREAKDOWN.md) lists
all 15 PIDs, their exact bytes and MiB, with a count of one per process.

| Role supported by evidence | Count in selected tree | PSS MiB | Evidence limit |
| --- | --- | --- | --- |
| Python direct-engine worker | 1 | 77.663086 | The collector puts the monitored root first, and the frozen runner executes the Python engine worker at that PID. |
| Unknown descendants | 14 | 498.208008 | Member records have no command line, executable, parent PID or role metadata. |
| Total | 15 | 575.871094 | All 15 readings belong to the same retained peak. |

The [frozen worker](../../benchmarks/head_to_head/worker.py) and collector at
`f2274a1` establish the root's identity. They do not identify each descendant.
No descendant was labelled as a Playwright driver, namespace helper, browser
main process, renderer, GPU, network service or zygote from its size or order.
Separate namespace receipts describe different runs. Their PIDs cannot be
joined to these observations without matching creation identities.

Across all 63 peaks, the root PSS median is 77.558594 MiB with a range of
76.711914–167.892578 MiB. The combined descendant median is 498.221680 MiB.
Those two medians need not sum to the tree median. Per-size-rank medians and
ranges are provided in the breakdown, explicitly without assigning roles.

The four largest processes in the selected tree account for 388.342773 MiB,
or 67.436% of its PSS. Four processes below 2 MiB each account for only
2.641602 MiB in total, or 0.459%. Their current combined PSS is a scale
reference. Removing a process can redistribute shared pages or work, so even
that sum is not a measured saving.

## Candidate reductions for a decision

These are design candidates and security assessments. No reduction was
implemented or measured. Browser flags and isolation remain unchanged.
The recorded 15 processes alone do not establish redundant work.

| Candidate | Evidence and possible scope | Security effect and validation needed | Assessment |
| --- | --- | --- | --- |
| Reduce allocations or retained data in the Python parent | This is the only individually identified role. It uses 77.663086 MiB in the selected tree. The archive cannot attribute those bytes to tokenizer, parser, imports or application objects. Obtain allocation evidence before choosing a change. | Can preserve process and trust boundaries. Exact token accounting, hidden filtering and output equivalence must remain intact. Any saving is unknown. | First investigation candidate. |
| Use the existing Turbo path when the caller accepts static extraction | The original mode medians are 61.176 MiB Turbo and 575.871 MiB Fidelity. Turbo already avoids the live browser, with the documented loss of client-rendered, iframe, shadow and delayed content. This changes the capability choice. | Retain destination validation and explicit incompleteness or escalation. Routing a page to static extraction must not silently claim full dynamic coverage. | Available mode tradeoff for eligible work. No new implementation. |
| Investigate an AeroBrowse protocol client for the browser bridge | The product starts Playwright. First identify its actual descendant and PSS in an approved future observation. The current archive cannot price removal or show the bridge is the largest member. | A replacement would need to preserve the isolated launcher, pinned network broker, CDP pipe handling, cleanup and error contracts. It adds protocol implementation and maintenance risk. | Consider only after role and allocation evidence. |
| Reuse an initialized browser within one owner/session | The original cell already reuses one engine for 20 warm navigations, so this archive already includes that reuse. There is no measured extra saving to claim. | Existing session boundaries can remain. Context and tab cleanup must retain their ownership rules. | Already represented in the measurement. |
| Pool a browser across owners or sessions | Might amortize some process cost at scale, but no multi-session workload or per-role attribution exists in this archive. Browser contexts provide separate storage state as described in documentation D1. | AeroBrowse's per-session resource enforcement and process retirement would need redesign. A shared process increases failure coupling. Storage isolation documentation alone does not prove a replacement OS security boundary. | Requires an explicit architectural decision and new isolation proof. |
| Collapse renderer processes or remove sandbox/site separation | No role data or measured benefit supports this. Chromium documentation D2 and D3 explains the protection provided by process separation. | Could weaken containment of compromised renderers and separation of cross-site data. It would conflict with the current requirement to retain isolation. | Reject within the current constraints. |
| Tune graphics, utility or namespace-helper process behavior | Their identities and memory are unconfirmed here. The four smallest members together are under 0.5% of the representative peak. A process-count target alone can miss the dominant allocations. | Effects depend on the exact change. Graphics changes require rendering and stability checks. Namespace helpers must retain broker-only egress and mount isolation. No safety or saving can be inferred from size. | No flag recommendation from this archive. |

The recommendation is to investigate allocations in the known parent and add
role metadata to a separately approved future measurement before choosing a
descendant reduction. Phase 4 itself launches no new browser and changes no
telemetry, product code, flags or isolation.

## Reproduction and verification

Run the stdlib-only analyzer from any directory using the prepared Python.
It reads the original gzip and saved manifests, verifies completeness, exports
the member and cell tables, and checks the historical hashes again.

```sh
python evidence/browser-footprint/analyze.py
node evidence/browser-footprint/verify.mjs
```

The independent Node verifier decompresses the original data separately,
recalculates all 63 PSS sums and the median, and compares every exported member
and cell. It also verifies the 27 original files and the recovery receipts.
Both scripts use existing runtimes and built-in modules. No dependency was
added. The full product gate had already passed immediately before this
analysis with 699 Python passes, seven skips and 22 Rust passes in
[recovery commit 713b011](../cpu-budget-recovery/RESULTS.md). Phase 4 adds only
analysis and documentation, so that gate was not repeated.

The archive SHA-256 is
`518191d70650046c2687da22676a5114428ef87b9f3d2a431f5f47454760f6ef`.
It matches the original receipt. The measurements belong to December 13 and
the direct engine at the frozen revision. They do not describe the current
supervised SDK footprint or the shorter cold-only lifetime. Shared pages are
apportioned by PSS, and sequential sampling can miss brief peaks. No live
claim about the current process roles or memory follows from this replay.
Hosted CI and macOS were not run. Phase 5 was not started.

## Documentation used for the security assessment

Official documentation was retrieved on December 16, 2026. The stored
[reference metadata](documentation.json) includes HTTP status and page hashes.
Only documentation was read. No competitor or browser implementation source
was inspected. These pages explain architecture and isolation. They cannot
identify the archived PIDs or prove AeroBrowse's effective browser sandbox.

- D1, Playwright Python, Isolation, at `https://playwright.dev/python/docs/browser-contexts`. Describes separate context state and the difficulty of cleaning all state between uses.
- D2, Chromium, Site Isolation, at `https://www.chromium.org/Home/chromium-security/site-isolation/`. Describes process separation as a defense against cross-site data compromise.
- D3, Chromium, Multi-process Architecture, at `https://www.chromium.org/developers/design-documents/multi-process-architecture/`. Describes containment and resource restrictions across processes.
