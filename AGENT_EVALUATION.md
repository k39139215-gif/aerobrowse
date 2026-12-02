# Optional AI-agent evaluation

Model-driven evaluation: **NOT RUN**. Missing OPENAI_API_KEY and
AEROBROWSE_EVAL_MODEL in this environment. No agent task success rate is claimed.
An opt-in GitHub Actions workflow at `.github/workflows/agent-evaluation.yml`
can run the same harness on a disposable isolated Linux runner. Configure the
repository secret `OPENAI_API_KEY` and repository variable
`AEROBROWSE_EVAL_MODEL`, then dispatch the workflow manually. Missing values
produce an explicit NOT_RUN receipt; the workflow does not print or artifact the
credential. This setup does not itself constitute a completed model evaluation.
The runnable harness is `python -m benchmarks.agent.run`; it invokes OpenAI
chat/completions with explicit model, temperature 0 and size-limited tool calls against
the actual AeroBrowse newline-stdio MCP server. No separate SDK is needed for
model HTTP calls. Credentials are not inherited by browser workers.

Six tasks: documentation fact, search/detail extraction, authenticated record
update/logout, multistep form, two-tab comparison, and stale-action recovery.
Each task runs a fresh owned HTTP fixture. The judge reads fixture/server state
and expected answers independently; model claims alone cannot set PASS.

Receipts include revision, model/configuration, outcome, errors, tool calls and retries,
end-to-end latency, incorrect actions, stale errors/recovery, cleanup and tokenizer
counts for the complete serialized MCP tool envelope including action metadata.
Response token counts exclude model chat-template overhead. Tool argument values,
full page content and authentication secrets are deliberately not persisted.

Deterministic browser workflow tests are separate:
`tests/browser/test_agent_workflows.py` covers the public supervised SDK and real
MCP subprocess login/update/logout, tabs/history/reload, search and multistep/stale
recovery. State assertions inspect record contents, login/logout counts and form
submission. Concurrent complete tasks run via `python -m benchmarks.agent.concurrency`.
They measure a tiny owned workload and do not establish production capacity,
fairness, indefinite stability or general autonomous-agent success.

An earlier source checkpoint, `dac1c1d`, passed the focused delegated Linux run
`45860943458`: 14 workflow, authentication, storage and error-document tests;
38 runtime passes and 2 Windows-only skips. The production Python source matches
`3e1d399` after CRLF normalization. The latest changes affect the harness/tests.

Local verification: 206 Python tests passed, with 21 native/platform skips and
67 browser deselections. A later focused rerun passed 46 tests. Ruff, formatting,
mypy and wheel/sdist build passed; all 18 wheel modules match the checkout.
Corrected measurement source `0530488` passed the focused workflow/kernel and
benchmark run `45864267717`. Full final-source CI `45864277407` has passed its
Python matrix,Rust,dependency and browser gates,including the mandatory cleanup soak. These are scripted
results, not model success. Historical phase2 evidence is kept separately.

The harness records complete content+structuredContent+isError+_meta envelopes,
including close responses used for cleanup. This is the application payload given
to the model, not JSON-RPC IDs, stdio framing or model chat-template overhead.
Provider/transport failure produces FAIL with a safe exception class and unverified
cleanup marked explicitly. No provider error bodies or API credentials are stored.
Retry count means error-bearing tool attempts, not an inferred reasoning retry;
incorrect-action count covers observable validation/type failures, not all possible
semantic mistakes. Independent fixture verdicts determine task completion.

Final full CI run45864277407 is SUCCESS at head0530488/tested merge1f59be05.
Browser68 passes/0 skips;kernel38 passes/2 Windows-only skips;all8 Python jobs
206 passes/21 explained skips;strict Rust/dependency gates pass. Soak739 cycles
in1801.544 seconds,zero observed orphan processes/permanent slots. All raw rows
and81 tested implementation Git blobs verified. See ENGINEERING_REPORT.md for
final before/after table,limits and remaining project requirements.
