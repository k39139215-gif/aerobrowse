# Per-fixture compatibility measurements

All fractions retain their denominators. Static CSR misses remain measured losses.
The exclusion column is prohibited-string exclusion, not conventional precision.
PSS/RSS are MiB at the same busiest complete PSS sample; exact bytes and PID
identities are in `after/results.jsonl`. Shared-page accounting and sequential
sampling limits apply. Empty expectations are shown as n/a.

| Fixture | Static recall | Browser recall | Static/browser exclusion | Static/browser correct actions | Static/browser table cells | Escalation | PSS MiB | RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| react | 0/5 | 5/5 | 1/1 / 1/1 | 0/6 / 6/6 | n/a / n/a | correct | 541.127 | 1147.742 |
| vue | 0/5 | 5/5 | 1/1 / 1/1 | 0/6 / 6/6 | n/a / n/a | correct | 538.939 | 1150.023 |
| angular | 0/5 | 5/5 | 1/1 / 1/1 | 0/6 / 6/6 | n/a / n/a | correct | 641.244 | 1255.023 |
| nextjs | 5/5 | 5/5 | 1/1 / 1/1 | 6/6 / 6/6 | n/a / n/a | correct | 539.210 | 1146.008 |
| same-frame-ssr | 1/2 | 2/2 | 6/6 / 6/6 | 0/1 / 1/1 | n/a / n/a | correct | 531.357 | 1139.582 |
| same-frame-csr | 0/2 | 2/2 | 6/6 / 6/6 | 0/1 / 1/1 | n/a / n/a | correct | 531.812 | 1141.453 |
| cross-frame-ssr | 2/2 | 2/2 | 9/9 / 9/9 | n/a / n/a | n/a / n/a | correct | 535.764 | 1148.344 |
| cross-frame-csr | 0/2 | 2/2 | 9/9 / 9/9 | n/a / n/a | n/a / n/a | correct | 531.671 | 1142.074 |
| shadow-ssr | 2/3 | 3/3 | 6/6 / 6/6 | 0/2 / 2/2 | n/a / n/a | correct | 526.764 | 1130.211 |
| shadow-csr | 0/3 | 3/3 | 6/6 / 6/6 | 0/2 / 2/2 | n/a / n/a | correct | 525.926 | 1132.305 |
| forms-ssr | 7/7 | 7/7 | 6/6 / 6/6 | 7/7 / 7/7 | n/a / n/a | correct | 531.088 | 1138.836 |
| forms-csr | 0/7 | 7/7 | 6/6 / 6/6 | 0/7 / 7/7 | n/a / n/a | correct | 531.173 | 1137.133 |
| lazy-ssr | 1/2 | 2/2 | 6/6 / 6/6 | 0/1 / 1/1 | n/a / n/a | correct | 528.232 | 1130.469 |
| lazy-csr | 0/2 | 2/2 | 6/6 / 6/6 | 0/1 / 1/1 | n/a / n/a | correct | 528.082 | 1135.691 |
| routing-ssr | 2/2 | 2/2 | 6/6 / 6/6 | 1/1 / 1/1 | n/a / n/a | correct | 524.885 | 1127.988 |
| routing-csr | 0/2 | 2/2 | 6/6 / 6/6 | 0/1 / 1/1 | n/a / n/a | correct | 526.846 | 1130.656 |
| tables-ssr | 10/10 | 10/10 | 6/6 / 6/6 | n/a / n/a | 12/12 / 12/12 | correct | 525.514 | 1129.406 |
| tables-csr | 0/10 | 10/10 | 6/6 / 6/6 | n/a / n/a | 0/12 / 12/12 | correct | 526.854 | 1130.086 |

## Engine differences

- react: static missing strings ["React inventory", "Important compatibility content", "Name state:", "choice state: a", "count: 0"]; missing actions [["Details route", "http://127.0.0.1:37029/"], ["Name", ""], ["Choice", ""], ["Increment", ""], ["Toggle dialog", ""], ["Disabled action", ""]]; extra actions []. Browser missing strings/actions: 0/0.
- vue: static missing strings ["Vue inventory", "Important compatibility content", "Name state:", "choice state: a", "count: 0"]; missing actions [["Details route", "http://127.0.0.1:41473/vue/details"], ["Name", ""], ["Choice", ""], ["Increment", ""], ["Toggle dialog", ""], ["Disabled action", ""]]; extra actions []. Browser missing strings/actions: 0/0.
- angular: static missing strings ["Angular inventory", "Important compatibility content", "Name state:", "choice state: a", "count: 0"]; missing actions [["Details route", "http://127.0.0.1:43863/angular/details"], ["Name", ""], ["Choice", ""], ["Increment", ""], ["Toggle dialog", ""], ["Disabled action", ""]]; extra actions []. Browser missing strings/actions: 0/0.
- same-frame-ssr: static missing strings ["Frame balance 42"]; missing actions [["Frame report", "http://127.0.0.1:44513/report"]]; extra actions []. Browser missing strings/actions: 0/0.
- same-frame-csr: static missing strings ["Same origin frame", "Frame balance 42"]; missing actions [["Frame report", "http://127.0.0.1:44513/report"]]; extra actions []. Browser missing strings/actions: 0/0.
- cross-frame-csr: static missing strings ["Cross origin frame", "Embedded content inaccessible: External report"]; missing actions []; extra actions []. Browser missing strings/actions: 0/0.
- shadow-ssr: static missing strings ["Shadow balance 73"]; missing actions [["Shadow report", "http://127.0.0.1:44513/shadow-report"], ["Shadow update", ""]]; extra actions []. Browser missing strings/actions: 0/0.
- shadow-csr: static missing strings ["Shadow account", "Shadow balance 73", "Slotted account"]; missing actions [["Shadow report", "http://127.0.0.1:44513/shadow-report"], ["Shadow update", ""]]; extra actions []. Browser missing strings/actions: 0/0.
- forms-csr: static missing strings ["Contact form", "Full name", "Choice", "Accept terms", "Personal", "Business", "Required note"]; missing actions [["Full name", ""], ["Choice", ""], ["Accept terms", ""], ["Personal", ""], ["Business", ""], ["Disabled action", ""], ["Send form", ""]]; extra actions []. Browser missing strings/actions: 0/0.
- lazy-ssr: static missing strings ["Late balance 84"]; missing actions [["Late report", "http://127.0.0.1:44513/late-report"]]; extra actions []. Browser missing strings/actions: 0/0.
- lazy-csr: static missing strings ["Hydrated catalog", "Late balance 84"]; missing actions [["Late report", "http://127.0.0.1:44513/late-report"]]; extra actions []. Browser missing strings/actions: 0/0.
- routing-csr: static missing strings ["Route overview", "Account overview"]; missing actions [["Open details", "http://127.0.0.1:44513/details"]]; extra actions []. Browser missing strings/actions: 0/0.
- tables-csr: static missing strings ["Balance sheet", "Account", "Balance", "Debit", "Credit", "Cash", "Bank", "42", "Nested", "9"]; missing actions []; extra actions []. Browser missing strings/actions: 0/0.
