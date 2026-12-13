# Static completeness criteria • 13 December 2026

Before any run, use the existing 18-case rendered oracle unchanged. Score a
fresh static fetch of every case. Count a miss when fewer than all required
strings appear in whitespace-normalized Markdown. Report both flagged and
unflagged misses, flags among complete cases and fetch failures separately.
A failed request has no usable observation. Require all 18 successful responses,
unchanged escalation decisions and zero prohibited strings in scored output.

Return static_incomplete_reasons on parsed static snapshots, including compact
output. Emit distinct codes once each in this order, regardless of DOM order.

1. `javascript_notice` for an existing enable-JavaScript notice, including noscript.
2. `javascript_shell` for an existing mount with fewer than 30 visible words.
3. `iframe` for an iframe with a src or srcdoc attribute, including empty attributes.
4. `custom_element` for a hyphenated tag, a hint of possible shadow content.

Only the first two drive needs_fidelity. Keep the previous visibility and
non-content exclusions. Noscript contributes only to notice text. Inspect
parsed tags and attributes, never strings in scripts, template payloads or
URLs. No names, markup, URLs or text from the page enter the codes. Use the
existing parse and limits. Keep transport failures and live snapshots separate.
Shared vectors must agree on exact order, duplicates, exclusions and thresholds.

| Expected reasons | Cases |
| --- | --- |
| javascript_shell | react, vue, same-frame-csr, cross-frame-csr, shadow-csr, forms-csr, tables-csr, lazy-csr, routing-csr |
| javascript_shell, custom_element | angular |
| iframe | same-frame-ssr, cross-frame-ssr |
| empty | nextjs, shadow-ssr, forms-ssr, tables-ssr, lazy-ssr, routing-ssr |

Prediction from the prior matrix is 11 flagged among 13 incomplete cases.
Late insertion and runtime shadow attachment on ordinary tags have no general
static signature here. The SSR shadow fixture has a declarative template on a
div. The specified detector excludes templates, so it will also miss that
case. A complete cross-origin notice still earns an iframe flag because the
child document is unavailable. A flag describes possible missing content.
An empty list gives no guarantee of completeness.

## Amendment • 13 December 2026

This amendment supersedes the table and prediction above before implementation
and measurement. Retain the original 18 cases, scoring rules and escalation.
Exclude the reserved names font-face, font-face-src, font-face-uri,
font-face-format, font-face-name, missing-glyph, color-profile and annotation-xml
from custom_element. Append a fifth distinct code, `declarative_shadow`, when
a parsed template has a shadowrootmode or legacy shadowroot attribute, even
if empty. Check the template itself after visibility checks and before skipping
its children. Ignore excluded ancestors and ordinary template contents. All
three structural signals are advisory. Only the two JavaScript signals escalate.

| Expected reasons in order | Original cases |
| --- | --- |
| javascript_shell | react, vue, same-frame-csr, cross-frame-csr, shadow-csr, forms-csr, tables-csr, lazy-csr, routing-csr |
| javascript_shell, custom_element | angular |
| iframe | same-frame-ssr, cross-frame-ssr |
| declarative_shadow | shadow-ssr |
| empty | nextjs, forms-ssr, tables-ssr, lazy-ssr, routing-ssr |

Predict 12 flagged misses out of 13. The shadow-ssr div has a declarative
template, so the fifth signal now covers it. The remaining predicted miss is
lazy-ssr. Late insertion and imperative shadow attachment on an ordinary
element can leave no static marker. Expect one flag among five complete cases
because cross-frame-ssr supplies its required notice without exposing the child.

Score three held-out documents separately using the predeclared strings in
tests/compatibility/held_out.json. They probe incidental flags on complete
article or UI text. Do not tune detectors to these documents. All three should
stay static. Report failures separately and keep the original denominator.

| Held-out case | Content | Expected reasons |
| --- | --- | --- |
| article-ad | article with a separate advertising iframe | iframe |
| light-ui | control in a web component with no shadow tree | custom_element |
| long-report | long server-rendered text with hyphenated section tags | custom_element |
