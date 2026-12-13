# Preflight · December 13, 2026

Windows Git reported branch codex/aerobrowse-rust-continuation at
1bec6d164e8e990996d48a49fe11f808245939a1. The working tree had eight
modified paths and three untracked paths, all unstaged. The pending SDK,
worker, MCP, token and test changes belong to [agent views](../agent-views/CRITERIA.md).
They were preserved. The current directory probe succeeded and
the existing Ubuntu venv reported Python 3.14.4. Git diff --check passed
with a line-ending warning for aerobrowse/output.py.

Read the changelog, [comparison](../head-to-head/RESULTS.md),
[navigation](../navigation/RESULTS.md) and their protocols. The prior
5,292-response comparison and 1,323-response navigation follow-up used
different product revisions. The latter still failed 63/63 article-ad
exclusions. Its shortened soak did not renew the earlier full gate.
These counts describe archived evidence. No benchmark, hosted CI or macOS
run was part of preflight. No previous progress or dependency ledger existed.
