# Allocation evidence renewal · December 17, 2026

The separately labelled renewal passed. All 21 raw responses replayed against
the unchanged scorer with exact Markdown and canonical JSON token counts and
serialized byte counts. Four allocation stages and all filename totals replayed.
The observed parent and fourteen descendants had no surviving identities after
exit, and the run cgroup was removed. The archived copy passed a second replay.

The unchanged original allocation directory, driver log and exit file were
searched. No raw pages or source boundary receipts were present there. Other
archives have not been exhausted. The new run does not recover the old one.

Three failing-first tests exercised source verification, page replay and complete
coverage. All four tests in the focused allocation and provenance invocation then
passed in 2.22 seconds. Touched-file Ruff and formatting passed. Focused mypy
passed for the allocation harness. No product or dependency changed.

The [protocol](PROTOCOL.md) ran from a Linux filesystem export of cd15d37.
All 1,468 frozen files matched at execution start and end. Source fingerprint
48b51851a73af9f5ff070019e1e6abc7192d78004bada191a49e7a7c2164a94a
covers 74 product and benchmark source files. The [freeze manifest](run/freeze.json),
[raw pages](run/pages.jsonl), [allocation rows](run/stages.jsonl),
[verification](run/verification.json) and [archived replay](replay.json) remain
available. Eleven data files have retained SHA-256 hashes.

| Stage | Traced live bytes | Traced peak bytes | Tracer overhead bytes |
| --- | ---: | ---: | ---: |
| After engine import | 4,114,573 | 4,343,741 | 3,020,656 |
| After first fetch | 36,787,021 | 37,117,894 | 25,771,120 |
| After 21 fetches | 36,785,361 | 42,580,429 | 25,780,240 |
| After close | 36,189,974 | 42,580,429 | 25,656,976 |

These observations cover Python allocations in the direct-engine parent. Native
tokenizer, Node and Chromium allocations are outside that metric. Collection and
15-frame tracing alter behavior. No latency, memory-improvement or sustained
stability claim follows from this diagnostic.

The initial Linux-only background launcher ended without a workload receipt or
exit file. Its empty stdout and recorded PID are retained. A hidden Windows
background process kept wsl.exe alive for the successful collection. That run
returned exit 0 with empty stderr. This launcher recovery changed no source.

Reproduce collection from a clean export with
`python -m benchmarks.phase2.allocation_profile run FREEZE_JSON EXTERNAL_OUTPUT`.
Replay with `python -m benchmarks.phase2.allocation_profile verify OUTPUT`.
The collector runs as the Linux observer and uses the existing delegated wrapper
for its unprivileged browser process. No allocation snapshot or pickle is loaded.
