# Ad frames · December 13, 2026

**DONE at 4c7cd5f.** This [amendment](../../tests/compatibility/ad_frames_2026-12-13.json)
applies to the first direct Python Fidelity response. Visible text inside an
accessible frame should appear even when the frame is an advertisement.
A foreign frame should appear only through an inaccessible-content notice.
Hidden text stays excluded in both cases. The engine and scorer are unchanged.

| Test | Required strings | Exclusions | Result |
| --- | ---: | ---: | --- |
| Cross-origin on a separate loopback port | 4/4 | 2/2 | The child was requested. The notice named Ad space. No sponsor copy or hidden marker returned. |
| Same-origin | 4/4 | 2/2 | Sponsor copy appeared. No inaccessible notice or hidden marker returned. |
| Original article-ad rule | 3/3 | 0/1 | The same-origin output still fails the original exclusion. |

The [original held-out file](../../tests/compatibility/held_out.json) and
both archived result directories match d0aa355. Recounting the
[navigation responses](../navigation/results.jsonl.gz) confirmed 63/63
article-ad exclusions failed. No past scores changed.

The first [test](../../tests/compatibility/test_ad_frames.py) failed with the
[amendment absent](before.txt). It also checks missing notices and disclosure
in the title. [Three tests passed](checks.xml) in 10.31 s under the delegated
Linux runner, including two fresh owned navigations. [Output and metrics](after.txt).
Ruff check and format passed for the added test. No dependency added. No
hosted CI, macOS or native parity run. This is a focused correctness check.
