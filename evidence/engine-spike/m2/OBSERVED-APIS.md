# Observed attempted API paths at the M2 stop

The unchanged eleven-case run passed eight cases and failed React, Vue and
Angular. This inventory comes only from saved diagnostics and exception
stacks. [observed-apis.json](observed-apis.json) retains every path, count,
stage and other diagnostic. [raw.jsonl](raw.jsonl) retains the source rows.
No framework or engine workload ran during this inventory.

| Fixture | Observed paths or unresolved identifiers | Recorded consequence |
| --- | --- | --- |
| React | `window.addEventListener`, `window.event`, `input.type`, `select.options`, `document.activeElement`, `window.HTMLIFrameElement` | An invalid `instanceof` right operand terminated the script. The stack identifies `getActiveElementDeep`. All five required strings and six actions were absent. |
| React | `div.oninput`, `input._valueTracker`, private `_reactListening...` and `__reactEvents$...` fields | The absent reads were logged. Their exact generated names remain in JSON. This run does not establish that each read is an API that must be implemented. |
| Vue | `window.trustedTypes`, unresolved `SVGElement` | A `ReferenceError` stopped the script in `resolveRootNamespace`. All five required strings and six actions were absent. |
| Angular | `window.MutationObserver`, `window.WebKitMutationObserver`, `window.IntersectionObserver`, `window.FileReader`, `navigator.geolocation`, `html.getAnimations`, `window.addEventListener`, unresolved `performance` | A console error reported the missing `performance` global. All five required strings and six actions were absent. The other reads alone do not establish required behavior. |
| Angular | `window.process` | An absent host capability was probed twice. This provides no reason to expose process access. |
| All eleven initial snapshots | `document.onDOMContentLoaded` | The facade's event dispatch reads this property. It is also logged on passing cases and is not a demonstrated blocker. |
| Routing SSR transition | `a.onclick`, `main.onclick`, `body.onclick`, `html.onclick`, `document.onclick` | These event-property reads occurred while the registered transition passed. |
| Routing CSR transition | The SSR transition paths plus `div.onclick` | The registered transition passed. |
| Forms, tables and lazy SSR/CSR | No additional paths beyond the common dispatch read | All eight initial cases passed. Both tables retained their twelve registered cells. |

The first failure can hide later requirements. Missing-property diagnostics
also include optional feature probes, framework private bookkeeping and
facade reads. Bare global references are not intercepted by the object
proxies. The saved Vue and Angular exception messages expose two such
identifiers, but they cannot establish a complete framework API inventory.
Angular's console error lacks a retained stack. No synthetic stack was added.

Angular's experimental page-level `success` flag was true despite that
console error. The acceptance scorer independently rejected its empty
required content. Preserve this reporting flaw with the stopped prototype.
It was not repaired after the failed acceptance gate.
