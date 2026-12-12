# Recovered checkout and explicit Rust MCP selection

Verified locally on 12 December 2026 (India time).

## Recovery

The former `obscura-page-diagnostics/aero-speed` directory lost its source during
the first comparison attempt. Git retained snapshot
`6b78fac998881df566e6a0a2a844bf3335933123`, titled
`Codex worktree snapshot: archive-cleanup`, timestamped 11:43:25 IST. Its parent
is the former detached HEAD `67f6b16b913aa95c41dfbc08eee6d38d4282f146`.
The snapshot contains 117 changed/added files relative to that parent, including
the portable features, native WebSocket work and newly added comparison harness.
The source-tree removal is consistent with that archive cleanup; the snapshot
does not identify who or what initiated archiving.

Restored this snapshot into
`C:\Users\kartik\.codex\worktrees\aerobrowse-rust-continuation\aero-speed`
on `codex/aerobrowse-rust-continuation` and successfully attached it to this chat.
The older handoff/checkouts were preserved. The original failed benchmark is not
performance evidence: files disappeared while it was running.

## Change

`aerobrowse mcp --engine native --native-binary /absolute/path/to/aerobrowse`
now explicitly selects the existing Rust MCP server. The equivalent module
entrypoint is `python -m aerobrowse.cli mcp --engine native ...`.
`AEROBROWSE_NATIVE_BINARY` can supply the executable path.

The launcher uses process replacement, preserving PID, stdio, environment,
signals and exit status. Python browser/SDK imports are deferred so they are
not loaded on this path. Selection failures are stderr-only and never fall back
to Python. Default Python behavior is preserved. This exposes existing Rust
execution through the CLI; it is not a new Rust implementation of the Python SDK.
Native Linux isolation configuration, one-session-per-connection limits and
always-Chromium behavior still apply.

## Measured baseline

`mcp-runtime-comparison.json` records six alternating rounds per runtime, with
the first round excluded from summaries. All 12 form workflows verified actual
DOM values after fill/click. No errors occurred. Each runtime has five measured
samples, one concurrent session, the same Chromium executable and local fixture.

| Metric | Python median (range), ms | Native Rust median (range), ms |
| --- | --- | --- |
| MCP process startup/initialize | 1824.88 (1688.70–1939.93) | 9.86 (8.46–13.55) |
| First navigation | 3929.09 (3839.82–4046.78) | 3259.04 (3218.95–3358.02) |
| Navigation + snapshot + fill + click + DOM verification | 4117.52 (4033.75–4254.07) | 3353.93 (3306.19–3406.74) |
| Entire session including startup/close | 6586.31 (6467.02–6648.81) | 3487.28 (3413.69–3603.53) |

The benchmark invokes each existing server directly. It does not measure the
new Python CLI wrapper's startup cost. The two implementations return different
metadata and have different capability limits. These observations support using
the existing native runtime for suitable workflows; they do not isolate language
effects or establish general website performance or complete parity.

A separate, untimed-for-comparison cProfile run of Python server startup/EOF
recorded 3.722 seconds under profiler overhead, with about 3.527 seconds cumulative
in import loading. This identifies import work as the startup cost being avoided.
Do not compare that profiled time against the unprofiled timing table. First
navigation dominates the form workflow, but its internal bottleneck has not been
profiled. No broad browser speedup attribution is established.

## Validation

- Locked native release build passed from the restored source.
- `mcp-runtime-comparison.xml`: 3 passed (the comparison plus Python/native portable-state regressions).
- `native-cli-unit.xml`: 11 passed, covering default/explicit Python MCP initialization and tools, deferred imports, missing/unusable native binaries, platform refusal, flag/environment selection, PID/stdio preservation and exact exit status.
- `native-cli-browser.xml`: 2 passed, 3 deselected. Both direct Rust and CLI-to-Rust entrypoints exercised owned-session isolation, live form actions, storage/cookies, diagnostics, PDF, screenshot, tabs, navigation and closure.
- Focused Ruff checks/formatting and mypy for the changed CLI passed. Discovery files were regenerated from maintained sources and `--check` passed; the generated full text also incorporates pre-existing source-doc changes absent from its older generated copy.

No push, merge or deployment was performed. Hosted CI and the broader feature
backlog in `FINAL-STATUS.md` remain open. Earlier verification receipts retain
their original scope and are not fresh passes for every feature in this turn.
