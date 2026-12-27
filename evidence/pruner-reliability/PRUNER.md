# Shared pruner correction receipts

12 December 2026, India time. Base c351a9b. Existing uncommitted launcher and
benchmark comparison work was preserved. All implementation is independent;
no third-party source was copied and no dependency was added.

## Findings

| Requested item | Result on restored checkout | Change |
| --- | --- | --- |
| Hidden ancestor actions | Already passed | Shared regression retained |
| Mixed-case hidden input actions | Rust already passed; Python failed | Python type comparison corrected |
| Hidden descendant labels | Ordinary hidden span already passed; SVG/non-content and hidden image alt failed | Rust uses retained tree-walk candidates and excluded ancestry for labels |
| Relative hrefs and sanitization | Already passed | Shared regressions retained |
| DOM JavaScript detection | Failed in Rust; Python failed hidden/template/noscript cases | Both use DOM-derived notices and mount/visible-word rules; one HTML parse per fetch |
| Mixed-case identity encoding | Failed | ASCII case-insensitive identity; other encodings still rejected |
| Title Markdown | Python includes ordinary title text | Rust preserves that behavior |
| Hidden title metadata | Additional leak reproduced in both cores | Extract title only after/through exclusion |

The same tests/vectors/pruner_cases.json is loaded by Python and included by the
Rust test at compile time. It has 22 cases, including exactly 29/30 visible words,
URLs without a base, credentials/query/fragment removal, nested hidden content,
script/template/noscript notices and title behavior. These vectors cover this
contract, not complete extraction or browser parity. Static actions remain
informational and non-executable.

## Before and after

- rust-before.txt: 18 passed, 2 failed (vector aggregate and encoding test).
- python-vectors-before.xml: 16 passed, 5 failed.
- rust-pruner-after.txt: 20 passed for the initial 21 vectors.
- title-before.xml: 21 passed, 1 failed; rust-title-before.txt fails the same hidden-title vector.
- title-after.xml: 22 passed. cargo-test.txt: 20 Rust tests passed including all 22 vectors.
- cargo-clippy.txt and cargo-fmt.txt: strict locked all-target/all-feature Clippy and formatting passed.

The confirmed failures are correctness measurements on this machine. No speed or
memory improvement was measured or claimed. The current Rust APIs use string
errors in many modules; no typed-error work was removed or replaced. Cargo's
prior exaggerated slogan was already absent; the description now also accurately
mentions the native Rust MCP interface.

## Native broker follow-up

Final review found the same case-sensitive identity check in NetworkPolicy's
browser request broker, beyond Turbo. An owned HTTP exchange regression failed
for IDENTITY, Identity and iDeNtItY (native-encoding-before.txt). The single-line
correction preserves rejection of gzip, stacked and unknown encodings. The test
checks exact response bytes and removal of the encoding header before CDP delivery.
native-encoding-after.txt records all 21 Rust tests passing; final-cargo-*.txt
records formatting, strict Clippy and the locked release build after this change.
