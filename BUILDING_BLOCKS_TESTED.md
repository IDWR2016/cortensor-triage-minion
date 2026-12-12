# Building Blocks Tested — Triage Minion (OpenMinion 0.1.25)

What we tested in the OpenMinion 0.1 Python SDK while building this agent,
what worked, and what did not. Tested 11 Dec 2026 on Python 3.12.3,
`openminion==0.1.25`, VM 1.5 CPU / 6 GB RAM (no GPU).

## 1. Install + CLI

- `pip install "openminion==0.1.25"` — **worked** (Python 3.11+ required).
- `openminion config init --provider echo --force` — **worked**; writes a
  credential-free echo config to `~/.openminion` (or `$OPENMINION_HOME`).
- `openminion run "hello"` — **worked**; returned `openminion: hello`.
- `openminion doctor` — **worked**; 11 checks pass (runtime, MCP, API
  connection, provider health, and more).
- `openminion doctor --check-turn` — **ran**; the turn itself succeeded,
  but the summary flagged the missing session file. Cosmetic.

## 2. Public API (`from openminion import ...`)

- `Agent`, `APIRuntime`, `AgentOutputValidationError`, `AgentRunResult`,
  `Handoff`, `MemoryBundle`, `OpenMinionConfig`, `ProviderError`,
  `TurnTimeoutError`, `subagent`, `tool` — **all importable** as documented.
- `@tool(min_scope="READ_ONLY", idempotent=True)` — **worked**; a
  function becomes a tool with a JSON schema derived from its annotations.
- `Agent(instructions, output_type, tools=[...], forced_tools=[...],
  session_id=...)` — **worked** as a constructor.
- `agent.run(message, timeout_seconds=..., approval_callback=...)` —
  **worked**; returns `AgentRunResult` with `.text`, `.output` (typed),
  `.session_id`, `.thread_id`.
- **Gotcha (found by testing): `forced_tools` is a CONSTRUCTOR argument
  of `Agent`, NOT a `run()` argument.** Passing it to `run()` raises
  `TypeError`. The docs' quickstart shows it in the constructor; do not
  copy it into `run()`.

## 3. Tool execution (the core finding)

- **With the echo provider, `forced_tools` does NOT cause tools to
  execute.** The echo provider always returns `tool_calls=[]` (verified
  in `EchoProvider.complete`, `src/openminion/modules/llm/providers/echo/
  adapter.py`). The runtime does not synthesize tool calls when the
  provider returns none, so the Agent returns the echoed text and no
  tool runs. The tools themselves are correct (direct test passed).
- **Deterministic echo completer (test double).** We monkey-patched
  `EchoProvider.complete` to emit exactly one scripted tool call per
  turn (`echo_completer.py`). Verified: the tool DID execute (the tool
  result appears in the message history). But the runtime's **closure
  judge** then failed (`closure_judge_exception` → turn marked
  unverified, "Inspect the closure judge before retrying"). The closure
  judge is model-backed and cannot verify a turn without a real model.
  Conclusion: **the full Agent tool loop cannot be demonstrated with
  echo, even with a completer.** A real model is required.
- **Guard that matters:** the runtime makes background provider calls
  that are NOT the agent's turn (the automatic memory extractor exposes
  only a `submit_output` tool). A completer must check that the scripted
  tool is actually exposed on the call (`request.tools`) before firing,
  or it will inject tool calls into the wrong turn.

## 4. Typed output + validation

- `Agent(output_type=TriageSummary)` with a Pydantic model — **worked**
  as a declaration; the runtime validates the reply against it.
- With echo, the reply is non-JSON text → `AgentOutputValidationError`
  is raised as documented. **The validation path itself works.**
- Our deterministic fallback (rebuild the summary from the report JSON)
  produces the same typed summary. **Worked.**

## 5. Approval callback (WRITE tool)

- `approval_callback` passed to `agent.run(...)` — **accepted** by the
  API. It was not exercised end-to-end because the WRITE tool never ran
  under echo (see §3). It is wired in `main.py` and logs + approves
  `out/`-only writes. Needs a real-model run to verify.

## 6. Sessions

- One shared `session_id` across 4 `Agent` instances (one per step) —
  **accepted**; the session is carried through `AgentRunResult.session_id`.
  Cross-turn memory continuity was not verified under echo (turns were
  unverified), and needs a real-model run.

## 7. Providers (from docs + source)

- **Echo**: credential-free, but returns no tool calls (see §3). Good for
  "does the CLI work", not for agents.
- **Z.ai (via the SDK's built-in `openai` entry, redirected)**:
  free model `glm-4.7-flash`, needs `ZAI_API_KEY`. **Tested 11 Dec
  2026, 18:17 WIB — VERIFIED run, 8/8 issues triaged** (see README
  Test status + `out/run_log.json`). There is no `zai` provider in
  the SDK — the `openai` entry in `agents.json` is pointed at
  `https://api.z.ai/api/paas/v4` with `api_key_env: "ZAI_API_KEY"`.
  This is the recommended free path for the demo video. Template:
  `config/agents.zai.example.json`.
- **Ollama**: local, no key. **Tested 11 Dec 2026.** Install required
  `zstd` (the `apt-get update` took 12 min on this VM's slow mirror;
  the Ollama bundle itself is 1.6 GB). Server runs, `qwen2.5:0.5b`
  (397 MB) pulls and answers. Two gotchas: (a) the VM's proxy env vars
  (`http_proxy`, `no_proxy` containing bracketed `[::1]`) break the
  SDK's HTTP client with `InvalidURL: Invalid port: ':1]'` — you must
  unset ALL proxy vars (and kill any already-running `openminion.daemon`,
  which holds the old env) before the Ollama provider works; (b) the
  model must be set in the config file (`agents.json` →
  `providers.ollama.model`), NOT via `OPENMINION_MODEL` — that env var
  is read by our app, not by the SDK, so the SDK silently defaults to
  `llama3.1` (HTTP 404 "model 'llama3.1' not found"). **Result: the
  0.5B model is NOT viable on this VM** — one turn took 229 s and ended
  with "[act] repeated identical tool calls detected without reaching a
  final answer". A bigger local model would be even slower on 1.5 CPU.
- **Cortensor Portal / Router**: experimental, limited access (docs).
  Not tested.
- **OpenAI / Anthropic / OpenRouter / DeepSeek / Groq / Cerebras /
  MiniMax**: need a paid key; not tested (out of scope for this build).

## 8. REA analysis (per Bos's instruction)

- REA 7.0.0 `rea analyze` on the cloned OpenMinion source **refused**
  with `unsupported_target` — REA's analyzer is for JavaScript/web/
  native targets; a Python codebase has no JS/HTML/package.json. No
  security refusal; the target is simply unsupported.
- `rea inspect-artifact` on `src/openminion` succeeded at inventory
  level only: 2,865 files, 400 directories, 3,191 nodes, 3,264 edges.
  Full evidence (3.7 MB) in the REA cache.
- Conclusion: **REA cannot semantically analyze Python source.** The
  source was read directly instead (the skill-sanctioned path when
  source is available). Public API confirmed from
  `src/openminion/__init__.py` and `src/openminion/api/agent.py`
  (Agent at line 66, `run` at 384, `run_stream` at 403).

## 9. Offline core, approval-deny, grounding guard (12 Dec 2026)

- `--offline` runs the same three tools with no SDK/key/network
  (the SDK import is optional in `triage_tools.py`/`main.py`);
  12 stdlib unit tests pass with and without the SDK installed.
  This exists because of finding #1 (echo cannot show the tool loop):
  reproduction should not depend on a provider or a rate limit.
- Approval gate is now a real gate: `--auto-approve no` writes
  nothing and exits 4 (tested). Previously the callback always
  approved — a demo of the hook, not of the decision.
- Grounding guard: a typed `TriageSummary` that validates against
  the schema but contradicts the tool-written report counts is
  rejected (`GroundingError`) and the deterministic summary is used
  instead. Schema-valid is not the same as true.
- Re-triage is idempotent: retrying a triage step (rate-limit
  retries in the Agent loop) replaces the decision instead of
  appending a duplicate that would corrupt the counts.

## 10. Typed summary native success + offline-vs-live benchmark (12 Dec 2026)

The 11 Dec model run's one failure was the typed `TriageSummary`: the
model was told only "Summarize this triage run." and its reply failed
Pydantic validation, so the deterministic fallback produced the summary
(`typed_summary_ok: false`). Fix, now in `main.py`
(`build_typed_summary_prompt` / `parse_typed_summary` /
`request_typed_summary`): the prompt carries the **explicit JSON
schema** plus the tool-written decisions as **grounding facts** (the
model counts severities itself; totals are not handed to it), the
reply is Pydantic-validated **and** grounding-checked, and a failure
is retried **once** with the validation error fed back. The
deterministic fallback and grounding guard remain as the safety net;
`typed_summary_ok` / `typed_attempts` / `validation_errors` are logged.

Proof (`scripts/typed_summary_proof.py`, same prompt/schema/retry/
validation code imported from `main.py`; artifact
`example-output/typed-summary-proof.json`): **12 Dec 2026 19:17 WIB,
Z.ai `glm-4.7-flash`, `typed_summary_ok: true` on attempt 1, grounding
check passed, no fallback, 2.7 s API latency, 675 tokens
(607 prompt / 68 completion), `response_format: json_object`.**
Honest first attempt the same evening (19:12 WIB) FAILED both tries:
at `max_tokens=512` this thinking model spent the whole budget on
reasoning and returned empty content (1,024 completion tokens, no
JSON) — fixed by `thinking: {type: disabled}` + `max_tokens=2048`.
Free-tier 429s were also hit and backed off. Finding for builders:
**budget reasoning tokens separately, or disable thinking for
structured-output turns, or your typed output silently comes back
empty.** The full Agent path still needs a raw `ZAI_API_KEY` for the
SDK provider; the proof script accepts that env var (judges) or a
local credential-surrogate helper (our run; no key in the process).

Benchmark — only numbers from real runs/logs above and in
`example-output/` (8 sample issues everywhere):

| Path | Date | Latency | Tokens | Typed summary | Result |
|---|---|---|---|---|---|
| Offline deterministic core (`--offline`, 3 runs) | 12 Dec 2026 | 0.015–0.073 s total | 0 (no model) | deterministic, grounding passed | 8/8, tool calls 1/8/1, counts 2/3/1/2 |
| Full Agent + Z.ai `glm-4.7-flash` (11 turns, free-tier pacing) | 11 Dec 2026 18:17 WIB | 1,319.6 s total (~22 min) | not recorded by SDK run log | **failed validation → fallback** (`typed_summary_ok: false`) | 8/8, tool calls 1/8/1, report correct |
| Typed-summary proof, attempt 1 config (`max_tokens=512`, thinking on) | 12 Dec 2026 19:12 WIB | 36.7 s (incl. 429 backoff) | 2,271 | failed ×2 (empty content) → fallback | honest failure, kept in git history of this file |
| Typed-summary proof, fixed config (schema + facts + JSON mode, thinking off) | 12 Dec 2026 19:17 WIB | 2.7 s | 675 | **native pass, attempt 1, grounding passed** | summary matches report exactly |

Reading: the deterministic core is ~4 orders of magnitude faster than
the paced free-tier Agent run and needs no key — that is the
reproducibility path. The model's value is tool selection +
orchestration on unseen queues, and with schema+facts+retry its typed
output now validates natively instead of falling back.
