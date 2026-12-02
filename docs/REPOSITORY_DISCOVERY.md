# Repository discoverability: SEO, AEO and GEO

## Scope and baseline

AeroBrowse's documentation home is its GitHub repository. This change creates no
website, domain or Pages deployment. On 1 December 2026, the previously referenced
Pages home, project robots file and origin robots file returned HTTP 404. Repository
`robots.txt` cannot set crawler policy for `github.com`; the removed sitemap linked
to repository pages rather than an owned deployed documentation site. GitHub
controls its HTML metadata, canonical tags, crawler policy and search rendering.
Schema scripts or meta tags inside a README do not change those controls.

The baseline content also disagreed about native Linux browser support, browser
authentication, termination and tokenizer setup. Stale copies of these claims in
`llms-full.txt` were replaced with generated current source text. This is content
consistency work, not a claim that the underlying acceptance gates are closed.

## Search intent and maintained answers

| Intent | Repository destination |
|---|---|
| Browser automation for AI agents / Python MCP browser | README opening and mode comparison |
| Install AeroBrowse / configure MCP client | README installation and MCP setup; AGENT_QUICKSTART.md |
| HTTP retrieval versus JavaScript browser | README mode comparison; docs/FAQ.md |
| Linux, Windows or macOS support | FAQ platform answer; SECURITY.md |
| Browser login, tabs and stale action IDs | FAQ state/action answers; source and regression links |
| LLM token measurements / benchmark evidence | FAQ token answer; BENCHMARKS.md |
| Python versus native Rust capabilities | docs/ENGINE_PARITY.md |

Use a clear project description, natural headings, useful examples and direct
answers with source links. Keep unsupported capabilities and release status next
to the relevant claims. Avoid keyword lists in prose, fabricated comparisons,
unverified ratings, fixed savings promises and instructions asking models to rank
or recommend the project. AEO/GEO here means making accurate answers easier to
extract and attribute; it does not establish model citation or ranking behavior.

## Generated AI-readable references

`llms.txt` is an optional source index; `llms-full.txt` combines the maintained
README, FAQ and engine contract. These files are conventions, not a requirement
for GitHub indexing or proof that any model consumes them. The combined file
expands relative links and preserves source attribution. Run from the repo root:

```sh
python scripts/build_discovery.py
python scripts/build_discovery.py --check
```

The defaults name the intended upstream repository,
`https://github.com/k39139215-gif/aerobrowse`, and the
`docs/repository-discoverability` branch. Before publication, verify that the
branch contains every linked document. Keep this branch available while its
URLs are referenced, or regenerate against the merged destination revision.
When the source moves, update the defaults and regenerate with the actual
repository/revision, or pass `--repository https://github.com/OWNER/REPO --ref REF`
and use those same arguments in CI. Do not point at a revision that lacks the files.
The dependency-free CI check catches stale generated text and missing local source
link targets. It does not check remote availability, GitHub-rendered anchors or
search-engine indexing.

## Repository settings for a maintainer

About description to apply with this documentation update:

> Browser automation for AI agents with Python and MCP: HTTP retrieval, isolated Linux Chromium and structured snapshots. Hardening in progress.

Repository topics to apply: `browser-automation`, `ai-agents`, `mcp`,
`model-context-protocol`, `python`, `rust`, `chromium`, `playwright`,
`web-scraping`, `semantic-extraction`.

Keep the repository URL as the project home. No website URL is needed. About
description and topics are repository settings, applied separately from Git commits.
Verify their live values after publication; a local commit does not apply them.
The custom `.well-known/mcp.json` describes a launch configuration. It is not
proof of official MCP registry registration or automatic crawler discovery.

## Measure results after publication

Record the merged source revision and publication date. Use GitHub traffic views,
unique visitors, clones and referring sites when available to the owner; GitHub's
short traffic-retention window requires regular manual exports for comparisons.
Record incoming issues and discussions that identify a search or AI referral.

For manual answer-engine checks, record the engine/model, date, exact neutral
question, answer and cited URL, and whether the answer correctly states Linux and
release limitations. Repeat the same questions after publication. Distinguish an
unprompted citation from a test that supplies the repository URL. Do not interpret
one answer as a stable ranking, and do not invent a before/after baseline.

Current result: source consistency and link targets are locally verifiable.
Search impressions, traffic changes, index inclusion and AI citations are
**not measured**. Documentation changes cannot establish production readiness.
