# What We Learned — Triage Minion (OpenMinion 0.1.25)

Findings, bugs, and rough edges for the Cortensor team, plus what we
would change. Tested 11 Dec 2026.

## Before vs After (the lesson behind the architecture)

Three ambiguous issues, run for real with
`python3 scripts/before_after.py` (full output in README):

- **Pure substring regex fails on wording.** "Author profile:
  terror-themed banner" triages as high/security ("t**error**",
  "**auth**or") though it is cosmetic; "Nit in the dialog, but the
  app crashes" stops at "nit" = low and buries a P0 crash; "Add
  support for longer sessions: expired tokens still accepted" reads
  as a medium feature request and masks a security hole. Word
  boundaries + severity-ordered precedence fix all three, with a
  reason string a human can audit.
- **Pure LLM fails on numbers.** Documented, not simulated: in the
  11 Dec real-model run the typed summary failed validation (no
  schema in the prompt) and a deterministic fallback had to build
  it. Even a schema-valid summary can hallucinate counts — our
  grounding guard rejects `critical=99` against a report saying 2,
  and the validation-feedback retry recovers.
- **Hybrid is the fix we would reuse.** Deterministic rubric owns
  decisions, model owns orchestration + typed summary, grounding
  guard owns truth-checking, human approval owns side effects.
  Proven natively 12 Dec: `typed_summary_ok: true`, attempt 1,
  2.7 s, 675 tokens, no fallback
  (`example-output/typed-summary-proof.json`).

## What worked well

1. **The public API is small and clear.** `Agent` + `@tool` + `run()` is
   enough to build a real agent in one afternoon. The quickstart example
   (`examples/starter/quickstart.py`) runs as documented.
2. **Typed output + validation is real.** `AgentOutputValidationError`
   fires exactly when the reply does not match the Pydantic model, and
   the error message names the field. This makes the "validate, then
   fall back" pattern easy to implement honestly.
3. **Tool scopes are enforced at the declaration level.** `@tool(
   min_scope="READ_ONLY", idempotent=True)` vs `WRITE` is a clean way to
   separate safe reads from side-effecting writes, and the approval
   callback is the right hook for gating writes.
4. **`openminion doctor` is genuinely useful.** 11 checks, clear output,
   and it catches a broken provider config before you waste a run.

## Bugs / rough edges

1. **Echo provider + `forced_tools` silently does nothing (the big one).**
   The echo provider always returns `tool_calls=[]`, and the runtime does
   not synthesize tool calls for `forced_tools`. So a first-time builder
   who follows the quickstart with the credential-free echo provider gets
   an agent that *looks* like it ran but never called a tool — with no
   error or warning. **Suggested fix:** either make the echo provider
   emit a tool call when `forced_tools` is set (so the offline demo
   actually exercises the tool), or emit a clear warning at runtime
   ("provider echo cannot call tools; use a real model or a test
   double"). The docs should say this explicitly on the quickstart page.
2. **The closure judge is invisible and model-dependent.** After a tool
   executes, the runtime runs a model-backed "closure judge" to verify
   the turn. With a non-model provider it throws `closure_judge_exception`
   and marks the turn unverified. There is no documented way to disable
   or stub the closure judge for offline testing, and the error message
   ("Inspect the closure judge before retrying") gives no actionable
   next step. **Suggested fix:** document the closure judge, and add a
   documented offline/test mode (or a `skip_closure_judgment` flag) so
   builders can test the tool loop without a model.
3. **`forced_tools` placement is a trap.** It is a constructor argument,
   but it reads naturally as a per-run option. Passing it to `run()`
   raises a bare `TypeError` with no hint. **Suggested fix:** accept it
   in `run()` too (or raise a clear error naming the correct location).
4. **Background provider calls are invisible.** The runtime's automatic
   memory extractor makes its own provider calls (exposing only
   `submit_output`) before the agent's turn. Anyone stubbing the
   provider (as we did) must guard against firing into those calls.
   This is not documented in the public API docs. **Suggested fix:**
   document that the runtime makes background provider calls and how to
   distinguish them (e.g. by the exposed tool set).
5. **The Hackathon #5 submission repo URL is missing.** Both the
   DoraHacks page and the Cortensor docs say "The repository URL will be
   added before kickoff" — but kickoff was 16 Oct 2026 and the URL is
   still not in the fetched page text (re-checked 11 Dec 2026 ~21:22
   WIB; the fetched copy is cached from 15 Oct 2026, so the live page
   could not be fully verified from here). A builder cannot submit a PR
   without it. **Suggested fix:** publish the template/submission repo
   URL on the DoraHacks page and in the docs.
6. **A 0.5B local model cannot run the Agent tool loop.** On a 1.5-CPU
   VM, one turn took 229 s and the model repeated the same tool call
   instead of finishing ("[act] repeated identical tool calls detected
   without reaching a final answer"). The SDK's minimum useful model is
   effectively much larger than the smallest Ollama pull. **Suggested
   fix:** document a minimum recommended model size for tool-calling
   agents (and the per-turn timeout needed on CPU-only machines).
7. **Proxy env vars break the Ollama provider.** The VM's `no_proxy`
   contains bracketed IPv6 (`[::1]`), and the SDK's HTTP client fails
   with `InvalidURL: Invalid port: ':1]'`. Worse, a stale
   `openminion.daemon` holds the old environment, so unsetting the vars
   in your shell is not enough — you must kill the daemon too.
   **Suggested fix:** the SDK should sanitize/ignore proxy env vars for
   localhost providers, or at least surface a clear error naming the
   offending variable.
8. **`OPENMINION_MODEL` is not read by the SDK.** The model must be set
   in the config file (`agents.json` → `providers.<name>.model`); the
   env var is ignored and the SDK silently falls back to its default
   (`llama3.1` for Ollama → HTTP 404). **Suggested fix:** honour
   `OPENMINION_MODEL` (and document it), or warn when the configured
   model is not pulled.

## What we would do differently

- **Start with a real model, not echo.** We spent the most time on the
  echo path (which cannot demonstrate the tool loop). The free Z.ai
  model (`glm-4.7-flash`, `ZAI_API_KEY`) or a local Ollama model should
  be the first thing a builder sets up — even for a "hello world" agent.
  (We then proved the local path: Ollama works, but a 0.5B model is too
  small/slow on a CPU-only VM — so the hosted free model is the
  practical first step, not a bigger local download.)
- **Test the tool loop with one tool first.** We built all three tools
  before discovering the echo limitation. One tool + one real-model run
  would have surfaced it in minutes.
- **Read the provider source early.** The echo adapter is ~60 lines and
  states plainly that it returns `tool_calls=[]`. Reading it first would
  have saved the debugging loop.

## Feedback for the hackathon

- The theme ("Beyond Agents: Building the Intelligence Layer") and the
  evaluation rubric (25% working functionality, 20% SDK usage, 20%
  reproducibility/demo, 25% building-block findings, 10% relevance) are
  clear and fair. The 25% weight on building-block findings is unusual
  and valuable — it is why this document exists.
- A **working offline demo path** (echo + a documented test double, or a
  tiny bundled local model) would lower the barrier a lot: right now a
  builder with no API key cannot produce a model-backed demo at all.
