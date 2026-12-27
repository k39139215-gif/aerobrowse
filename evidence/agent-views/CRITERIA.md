# Budgeted reading and changes · 13 December 2026

The Python SDK and Python MCP server currently return all text and controls
in both full and compact modes. Keep those modes unchanged. Add an opt-in
view at the supervised worker boundary. Native MCP stays independent.

- On fetch/navigate or snapshot, max_tokens (integer 512–32768) caps the
  existing canonical JSON metric including request/session IDs and excluding
  serialized_output itself and transport framing. Use the actual tokenizer.
  Label page data untrusted. Keep title, URL, engine, static signals and live
  generation. Page through exact Markdown and whole compact actions in source
  order. Never truncate a control or silently skip a character. Page boundaries
  can split Markdown syntax. Allow up to 256 actions and 65,536 code points
  per chunk. If metadata or an individual action cannot fit, return
  TOKEN_BUDGET_TOO_SMALL. Return explicit tokenizer failures. Do not send an
  oversized page in an error. Reject invalid bounds and ambiguous options.
- Pass the returned next_cursor to snapshot with a budget. A continuation
  advances the same capture without fetching or minting a generation. Keep
  one view in the owned worker. Reject stale, replayed or foreign cursors.
  Intervening actions invalidate paging. A session never reads another's view.
- Pass a snapshot_id as since on a fresh budgeted snapshot to compare the last
  budgeted capture, including after an interaction. For each of text and actions,
  report one replacement span after stripping common prefix and suffix. Include
  only new content, with cursors for long replacements. Compare ordered compact
  action properties except IDs, preserving duplicates. Report title/URL changes.
  Never promote static actions or reuse old handles. Return STALE_SNAPSHOT for
  unavailable bases, including after explicit navigation or a tab switch.
- Verify red before green. Independently count canonical JSON with real bundled
  tokens, reconstruct multilingual content, check omissions and duplicate actions,
  exercise live and static SDK and stdio MCP, owner isolation, errors and recovery.
  Report any failures. No performance, general compatibility or soak claim.

## Follow-up checks · December 13, 2026

Reject invalid budgeted navigation before resetting the public SDK's page
state. Preserve the previous cursor on validation errors. To bound the work
for repeated large labels, probe one complete action before expanding the
candidate batch. An oversized first action must fail without serializing
the rest. Keep the last page eligible to fit without a continuation token.
Compare full, compact, paged and changed content on an owned page. Independently
encode each result and report both the first page and the cost of reading all
pages.
