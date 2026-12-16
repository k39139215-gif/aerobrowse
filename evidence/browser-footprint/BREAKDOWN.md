# Archived Fidelity memory breakdown

The actual median cell is forms-ssr, round 2, at request index 20.
All values below belong to that one complete observation.
MiB is 1,048,576 bytes. A count of one denotes one archived process.

| Member | PID | Role supported by archive | Count | PSS bytes | PSS MiB |
| --- | --- | --- | --- | --- | --- |
| 1 | 13597 | Python direct-engine worker | 1 | 81,435,648 | 77.663086 |
| 2 | 13599 | Unknown descendant | 1 | 129,630,208 | 123.625000 |
| 3 | 13611 | Unknown descendant | 1 | 212,992 | 0.203125 |
| 4 | 13612 | Unknown descendant | 1 | 192,512 | 0.183594 |
| 5 | 13613 | Unknown descendant | 1 | 109,097,984 | 104.043945 |
| 6 | 13615 | Unknown descendant | 1 | 1,277,952 | 1.218750 |
| 7 | 13617 | Unknown descendant | 1 | 1,086,464 | 1.036133 |
| 8 | 13620 | Unknown descendant | 1 | 20,499,456 | 19.549805 |
| 9 | 13621 | Unknown descendant | 1 | 15,935,488 | 15.197266 |
| 10 | 13668 | Unknown descendant | 1 | 38,009,856 | 36.249023 |
| 11 | 13670 | Unknown descendant | 1 | 10,005,504 | 9.541992 |
| 12 | 13702 | Unknown descendant | 1 | 53,463,040 | 50.986328 |
| 13 | 13713 | Unknown descendant | 1 | 17,781,760 | 16.958008 |
| 14 | 13714 | Unknown descendant | 1 | 87,043,072 | 83.010742 |
| 15 | 13643 | Unknown descendant | 1 | 38,172,672 | 36.404297 |
| Total | — | One known root and 14 unknown descendants | 15 | 603,844,608 | 575.871094 |

The CSV retains PID plus creation time for every member of all 63 cells.
A member index is archive order. It is not a stable role between cells.

| Role supported by evidence | Count in this tree | PSS MiB |
| --- | --- | --- |
| Python direct-engine worker | 1 | 77.663086 |
| Unknown descendants | 14 | 498.208008 |

## All 63 cells by PSS rank

Ranks are descending PSS within each separate tree. They do not identify
browser roles. These per-rank medians cannot be added to reconstruct the
median tree, because the medians can come from different cells.

| Size rank | Observations | Median MiB | Minimum–maximum MiB |
| --- | --- | --- | --- |
| 1 | 63 | 123.367188 | 122.945312–234.801758 |
| 2 | 63 | 104.043945 | 102.000000–225.697266 |
| 3 | 63 | 83.344727 | 77.222656–167.892578 |
| 4 | 63 | 77.039062 | 69.759766–107.283203 |
| 5 | 63 | 51.246094 | 48.916016–52.093750 |
| 6 | 63 | 36.583008 | 34.406250–48.164062 |
| 7 | 63 | 34.958008 | 30.793945–37.287109 |
| 8 | 63 | 19.897461 | 19.549805–20.166016 |
| 9 | 63 | 17.207031 | 16.958008–17.480469 |
| 10 | 63 | 15.375977 | 15.148438–15.756836 |
| 11 | 63 | 9.788086 | 9.541992–10.012695 |
| 12 | 63 | 1.352539 | 1.218750–1.407227 |
| 13 | 63 | 0.986328 | 0.928711–1.047852 |
| 14 | 63 | 0.208984 | 0.201172–0.218750 |
| 15 | 63 | 0.185547 | 0.181641–0.204102 |

## Per-cell peaks

| Fixture | Round | JSONL line | Peak PSS MiB | Processes |
| --- | --- | --- | --- | --- |
| angular | 1 | 12 | 899.517578 | 15 |
| angular | 2 | 95 | 890.507812 | 15 |
| angular | 3 | 178 | 883.458984 | 15 |
| article-ad | 1 | 76 | 585.289062 | 15 |
| article-ad | 2 | 159 | 583.348633 | 15 |
| article-ad | 3 | 242 | 585.079102 | 15 |
| cross-frame-csr | 1 | 31 | 606.149414 | 15 |
| cross-frame-csr | 2 | 114 | 620.140625 | 15 |
| cross-frame-csr | 3 | 197 | 604.384766 | 15 |
| cross-frame-ssr | 1 | 28 | 600.095703 | 15 |
| cross-frame-ssr | 2 | 111 | 611.937500 | 15 |
| cross-frame-ssr | 3 | 194 | 597.574219 | 15 |
| forms-csr | 1 | 47 | 582.929688 | 15 |
| forms-csr | 2 | 130 | 583.226562 | 15 |
| forms-csr | 3 | 213 | 577.641602 | 15 |
| forms-ssr | 1 | 44 | 578.979492 | 15 |
| forms-ssr | 2 | 127 | 575.871094 | 15 |
| forms-ssr | 3 | 210 | 573.232422 | 15 |
| lazy-csr | 1 | 53 | 573.714844 | 15 |
| lazy-csr | 2 | 140 | 568.034180 | 15 |
| lazy-csr | 3 | 223 | 564.957031 | 15 |
| lazy-ssr | 1 | 50 | 569.531250 | 15 |
| lazy-ssr | 2 | 133 | 568.350586 | 15 |
| lazy-ssr | 3 | 220 | 564.442383 | 15 |
| light-ui | 1 | 79 | 556.272461 | 15 |
| light-ui | 2 | 162 | 557.416016 | 15 |
| light-ui | 3 | 245 | 557.084961 | 15 |
| long-report | 1 | 82 | 567.674805 | 15 |
| long-report | 2 | 165 | 564.921875 | 15 |
| long-report | 3 | 252 | 564.703125 | 15 |
| nextjs | 1 | 15 | 647.680664 | 15 |
| nextjs | 2 | 98 | 649.596680 | 15 |
| nextjs | 3 | 181 | 646.391602 | 15 |
| react | 1 | 2 | 670.205078 | 15 |
| react | 2 | 85 | 672.597656 | 15 |
| react | 3 | 172 | 661.361328 | 15 |
| routing-csr | 1 | 63 | 565.530273 | 15 |
| routing-csr | 2 | 146 | 567.663086 | 15 |
| routing-csr | 3 | 229 | 566.947266 | 15 |
| routing-ssr | 1 | 60 | 572.359375 | 15 |
| routing-ssr | 2 | 143 | 566.916992 | 15 |
| routing-ssr | 3 | 226 | 563.602539 | 15 |
| same-frame-csr | 1 | 21 | 602.453125 | 15 |
| same-frame-csr | 2 | 108 | 600.570312 | 15 |
| same-frame-csr | 3 | 191 | 596.505859 | 15 |
| same-frame-ssr | 1 | 18 | 601.015625 | 15 |
| same-frame-ssr | 2 | 101 | 597.496094 | 15 |
| same-frame-ssr | 3 | 188 | 601.501953 | 15 |
| shadow-csr | 1 | 37 | 571.667969 | 15 |
| shadow-csr | 2 | 124 | 574.401367 | 15 |
| shadow-csr | 3 | 207 | 571.772461 | 15 |
| shadow-ssr | 1 | 34 | 571.797852 | 15 |
| shadow-ssr | 2 | 117 | 574.161133 | 15 |
| shadow-ssr | 3 | 204 | 570.105469 | 15 |
| tables-csr | 1 | 69 | 567.395508 | 15 |
| tables-csr | 2 | 156 | 574.958008 | 15 |
| tables-csr | 3 | 239 | 570.970703 | 15 |
| tables-ssr | 1 | 66 | 573.211914 | 15 |
| tables-ssr | 2 | 149 | 573.849609 | 15 |
| tables-ssr | 3 | 236 | 572.113281 | 15 |
| vue | 1 | 5 | 645.324219 | 15 |
| vue | 2 | 92 | 637.504883 | 15 |
| vue | 3 | 175 | 663.109375 | 15 |
