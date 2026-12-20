# M3 iframe and open-shadow DOM result

M2 recovery passed its registered 11-case compatibility gate and was committed as `18c792a`. This milestone then ran the owned M3 fixtures for same-origin frames, cross-origin frames, and open shadow roots in both SSR and CSR forms.

## Gate

The focused failing-first and regression suite passed **15 tests**. The dedicated M3 matrix passed **6/6 cases** with these totals. Its six raw rows are retained in `raw.jsonl`, and `verify.py` independently recomputes the scores and tokenizer counts in `verification.json`.

| Check | Result |
| --- | ---: |
| Required strings | 14 / 14 |
| Required actions | 6 / 6 |
| Hidden markers | 0 / 42 leaked |
| Network requests | 8, all through `SafeTransport` |
| Scorer failures | 0 |
| Independent tokenizer audits | 6 / 6 |

The unchanged M2 matrix was rerun from the same checkout with the existing fixture hashes and passed **11/11**. Its output is retained at `/home/kartik/aerobrowse-linux/m2-regression-run-20261214`. The first attempt without the existing cgroup environment failed before the worker started with a permission error while creating a cgroup. It produced no product result. The successful rerun reused the existing isolation cgroup, matching the recovery runner behavior.

Independent M2 replay of the retained recovery snapshot passed. It recorded 11 tokenizer audits, 57/57 strings, 36/36 actions, 24/24 table cells, 7/7 action states, 0/51 hidden leaks, and 2/2 routing transitions.

## Behavior implemented

- Same-origin iframe responses are fetched through the existing policy-bound transport, checked against the parent origin after redirects, and serialized into the visible extraction tree. Frame text and actions are visible when the origin matches.
- Cross-origin iframe responses expose no `contentDocument` and no frame text. The parent still receives the existing inaccessible-content notice. No cross-origin iframe request is made.
- Dynamic CSR iframes are discovered after script and timer processing. They use the same origin check and transport path.
- Open declarative and imperative shadow roots are represented separately from light DOM. Open roots expose `shadowRoot`, `mode`, and `host`. Declarative `<template shadowrootmode='open'>` content is promoted into the root. `<slot>` distributes light children into the serialized visible tree. Hidden content remains excluded by the existing semantic pruner.

## Limits

The implementation covers the six owned M3 cases and does not claim broad browser parity. Closed shadow roots, nested browsing contexts, sandbox flags, postMessage, navigation inside a frame, and general browser layout remain outside this milestone. M4 cold, warm, PSS, process, and lifecycle criteria remain unmeasured and were not started.

The run receipts report WSL dates on December 20, 2026 while the client date context is December 14, 2026. Raw evidence is retained without changing those timestamps. The retained raw-row SHA-256 is `b3bb8cb37a57f32de4a0995c4e976bf2efe4e89318e9a9d671b2436609bdb9fd`.
