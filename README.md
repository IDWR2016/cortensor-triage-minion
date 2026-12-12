# Triage Minion — Cortensor Hackathon #5

An OpenMinion-powered **issue triage agent**: it loads a queue of software
issues, triages each one against a public, deterministic rubric (severity,
priority, area, reason), writes a structured report (Markdown + JSON), and
returns a typed summary — all through the **OpenMinion 0.1 Python SDK**.

Built for **Cortensor Hackathon #5 — "Beyond Agents: Building the
Intelligence Layer"** (DoraHacks, $1,150 in $COR).
Target: **top 3** (Bos's standing target for all DoraHacks competitions).

## Before vs After: why hybrid, in three ambiguous issues

Pure regex misfires on wording; a pure LLM can invent numbers. The
hybrid splits the job: deterministic rubric decides (auditable),
model orchestrates + summarizes, grounding guard rejects any summary
that contradicts the tool-written report. Reproduce the table
yourself — stdlib only, no key:

```bash
python3 scripts/before_after.py
```

Real output of that script (run 12 Dec 2026; "before" = plain
substring search over the same keyword lists, first keyword in text
order wins — the typical quick script):

```text
A. Substring trap (cosmetic, looks scary)
  issue : Author profile: terror-themed banner slightly off-center
  before: {"severity": "high", "matched": "error", "area": "security", "area_keyword": "auth"}
  after : {"severity": "low", "priority": "P3", "area": "ui", "reason": "matched keyword 'cosmetic' -> severity low; area 'ui' via 'ui'.", ...}
B. Low word first, critical problem second
  issue : Nit in the dialog, but the app crashes on startup
  before: {"severity": "low", "matched": "nit", "area": "core", "area_keyword": "crash"}
  after : {"severity": "critical", "priority": "P0", "area": "core", "reason": "matched keyword 'crash' -> severity critical; area 'core' via 'crash'.", ...}
C. Feature wording hiding a security hole
  issue : Add support for longer sessions: expired tokens still accepted
  before: {"severity": "medium", "matched": "support", "area": "security", "area_keyword": "auth"}
  after : {"severity": "critical", "priority": "P0", "area": "security", "reason": "matched keyword 'security' -> severity critical; area 'security' via 'security'.", ...}
```

- **A** — substring regex pages the security team for a cosmetic
  banner ("t**error**" → error, "**auth**or" → auth). Word-boundary
  matching does not.
- **B** — first-match regex stops at "nit" and buries a startup
  crash at low. Severity-ordered precedence promotes it to P0.
- **C** — polite feature wording ("add support…") masks an expired-
  token security hole at medium. Precedence surfaces it as P0.

**And the LLM-only failure is documented, not simulated.** In the
11 Dec real-model run, the typed `TriageSummary` failed validation
(the model was given no schema), so a deterministic fallback built
it — `typed_summary_ok: false` in the run log. Schema-valid is not
enough either: a summary claiming `critical=99` against a report
saying 2 is rejected by the grounding guard
(`test_grounding_guard_rejects_wrong_summary`; the retry test feeds
that error back and recovers). Since 12 Dec the prompt carries the
explicit schema + grounding facts, and the native path is proven on
a real model — the actual proof log, verbatim from
`example-output/typed-summary-proof.json` (12 Dec 2026 19:17 WIB,
no secret in it):

```text
$ ZAI_API_KEY=... python3 scripts/typed_summary_proof.py
{
  "proof": "typed TriageSummary native on a real model (same prompt/schema/retry/validation as main.py)",
  "timestamp_wib": "2026-12-12T19:17:03+07:00",
  "provider": "zai (OpenAI-compatible endpoint)",
  "model": "glm-4.7-flash",
  "typed_summary_ok": true,
  "typed_attempts": 1,
  "validation_errors": [],
  "grounding_check": "passed",
  "latency_seconds_total": 2.744,
  "api_latency_seconds": 2.727,
  "http_retries_429": 0,
  "response_format": "json_object",
  "token_usage": {"prompt_tokens": 607, "completion_tokens": 68, "total_tokens": 675},
  "summary": {"triaged": 8, "critical": 2, "high": 3, "medium": 1, "low": 2,
              "top_priority_id": "issue-001",
              "report_markdown": "example-output/triage-report.md"},
  "fallback_used": false
}
```

2.7 s, 675 tokens, attempt 1, **no fallback** — the model emitted a
summary that passed Pydantic validation *and* matched the
tool-written report. That is the "after": the model can be wrong,
but it cannot silently publish wrong numbers.

## What it does (one useful, repeatable workflow)

1. **Load** — reads issue files from `issues/` (8 sample issues, JSON).
2. **Triage** — for each issue, calls `triage_issue` (deterministic public
   rubric `triage-rubric-v1`: severity critical/high/medium/low by keywords,
   priority P0–P3, area security/performance/docs/api/ui/core/general, plus a
   reason citing the matched keyword).
3. **Report** — calls `write_report` (approval-gated WRITE tool) to write
   `out/triage-report.md` + `out/triage-report.json`.
4. **Summarize** — returns a typed `TriageSummary` (Pydantic) with counts;
   if the provider cannot emit valid structured output, a deterministic
   fallback builds the same summary from the report JSON.

Every run writes `out/run_log.json` with counts, durations, tool calls,
provider, session id, and report paths — so the result is **measurable and
verifiable**.

## Architecture: hybrid deterministic + LLM (anti-hallucination by design)

This is deliberately **not** "ask the model to triage and hope", and not
a regex wrapper either. Each layer does what it is trustworthy at:

| Layer | Owns | Why |
|---|---|---|
| **Model** (any OpenMinion provider) | selecting which tool to call, and emitting the typed `TriageSummary` | language + orchestration; swappable inference |
| **Deterministic rubric** (`triage-rubric-v1`, public) | every severity/priority/area decision + reason | reproducible, auditable, same input → same report |
| **Grounding guard** | rejecting a schema-valid summary whose counts contradict the tool-written report | schema-valid ≠ true; a hallucinated count never publishes |
| **Human approval gate** | the WRITE tool (`--auto-approve no` writes nothing, exit 4) | side effects need a decision, not a default |

The typed-summary step gives the model the explicit JSON schema plus
the tool-written decisions as grounding facts, retries **once** with
the Pydantic/grounding error fed back, and only then falls back to a
deterministic summary — with `typed_summary_ok`, `typed_attempts`, and
`validation_errors` recorded in the run log either way. In production
terms: the model can be wrong, but it cannot silently publish wrong
numbers. That is the pattern we would reuse for release/QA/monitoring
agents on Cortensor's swappable inference.

## Why this fits the theme

- **Real work, not chat**: the agent reads real files, applies a rule,
  and produces a real artifact (a report) that a team can act on.
- **Measurable**: severity/priority counts, per-step durations, and the
  report are all written to disk and checkable (`out/run_log.json`).
- **Repeatable**: same input → same triage (the rubric is deterministic);
  run it twice and the report is identical.
- **Meaningful OpenMinion usage**: `@tool` definitions with scopes
  (`READ_ONLY` / `WRITE`, idempotent flags), `Agent` with `forced_tools`,
  a shared session across 4 steps, an approval callback for the WRITE tool,
  and a typed Pydantic output with a validated fallback.

## Quickstart

**Zero-install reproduction (judges: start here).** No SDK, no API key,
no network — the deterministic core runs the same three tools and writes
the same report in under a second:

```bash
python3 main.py --offline
python3 -m unittest test_triage -v        # 17 tests, stdlib only
python3 main.py --offline --auto-approve no   # denied write: nothing
                                              # written, exit code 4
```

**Full Agent path** (model selects the tools; see "Run with a real
model" below for provider setup):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # openminion==0.1.25
python main.py
```

Note: the credential-free echo provider cannot demonstrate the tool
loop (it never emits tool calls — see `WHAT_WE_LEARNED.md` #1), which
is exactly why `--offline` exists. Offline mode never claims
model-selected tool use; that is proven by the verified run below.

Output: `out/triage-report.md` (counts + action queue + reasons),
`out/triage-report.json`, `out/run_log.json`.
Judge map: [`JUDGING.md`](JUDGING.md).

## Run with a real model

> **Honest config note — read this first.** OpenMinion 0.1.25 has **no
> `zai` provider**: provider names are hardcoded in the SDK. The working
> setup below does **not** add a provider; it redirects the SDK's built-in
> `openai` provider entry to Z.ai's OpenAI-compatible endpoint. The
> `OPENMINION_PROVIDER=zai` / `OPENMINION_MODEL=glm-4.7-flash` env vars
> are read by **our app** (`main.py`: run logging + echo detection) —
> the SDK ignores them. The model the SDK actually uses comes from the
> config file, so it **must** be set there.

1. Get a free key at [z.ai](https://z.ai) and export it:
   ```bash
   export ZAI_API_KEY=<your free key>
   export OPENMINION_PROVIDER=zai
   export OPENMINION_MODEL=glm-4.7-flash
   ```
2. Point OpenMinion at a home directory whose
   `.openminion/agents.json` redirects the `openai` entry to Z.ai:
   ```bash
   export OPENMINION_HOME=$PWD/.openminion-home
   ```
   The redirect is exactly this (see the ready-made template in
   `config/agents.zai.example.json` — copy it into a fresh home dir,
   never commit a home dir that contains a real key):
   ```json
   "agents": { "openminion": { "provider": "openai" } },
   "providers": {
     "openai": {
       "api_key_env": "ZAI_API_KEY",
       "base_url": "https://api.z.ai/api/paas/v4",
       "model": "glm-4.7-flash"
     }
   }
   ```
   `api_key` itself stays empty in the file — the key comes only from
   the `ZAI_API_KEY` env var.
3. Proxy gotcha (see `WHAT_WE_LEARNED.md` §7): if your shell sets
   proxy vars, `no_proxy` must exclude `[::1]` (or unset all proxy
   vars), otherwise the SDK's HTTP client fails with
   `InvalidURL: Invalid port: ':1]'`. If a stale `openminion.daemon`
   is already running with the old environment, kill it first — it
   holds the old env.
4. Run it:
   ```bash
   python main.py
   ```

With a real model, the model selects the tools itself. In the 11 Dec
verified run the typed `TriageSummary` failed validation (the model
was given no schema), so the deterministic fallback built it
(`typed_summary_ok: false`). Since 12 Dec the summarize prompt carries
the explicit JSON schema + grounding facts with one
validation-feedback retry, and the native path is proven on
`glm-4.7-flash`: `typed_summary_ok: true`, attempt 1, 2.7 s, 675
tokens (`example-output/typed-summary-proof.json`, reproduce with
`ZAI_API_KEY=... python3 scripts/typed_summary_proof.py`). The report
itself is always produced by the tools, never by the model free-form.

Local Ollama alternative (no key; install Ollama, then pull a model —
note the 0.5B model is NOT viable for the tool loop on a CPU-only VM,
see Test status):

```bash
export OPENMINION_PROVIDER=ollama
export OPENMINION_MODEL=qwen2.5:0.5b
python main.py
```

## Files

| File | What it is |
|---|---|
| `main.py` | Orchestrator: 4 Agent turns, one shared session, run log |
| `triage_tools.py` | The 3 `@tool` definitions + the public rubric |
| `echo_completer.py` | Deterministic echo test double (echo provider only) |
| `issues/` | 8 sample issues (JSON) |
| `requirements.txt` | `openminion==0.1.25` |
| `test_triage.py` | 17 offline unit tests (rubric, dedup, approval-deny, grounding guard, typed-summary retry) |
| `scripts/typed_summary_proof.py` | Proves the typed summary succeeds natively on a real model (same prompt/schema/retry as `main.py`) |
| `scripts/before_after.py` | Reproduces the Before vs After table: naive substring regex vs the hybrid rubric on 3 ambiguous issues |
| `JUDGING.md` | Rubric → evidence map for judges |
| `BUILDING_BLOCKS_TESTED.md` | What was tested in the SDK + findings |
| `WHAT_WE_LEARNED.md` | Bugs / rough edges / feedback for Cortensor |

## Verify the result

```bash
cat out/triage-report.json          # severity + priority counts
cat out/run_log.json                # steps, durations, provider
python -c "import json; d=json.load(open('out/triage-report.json')); print(d['severity_counts'], d['priority_counts'])"
```

Expected on the 8 sample issues:
`severity_counts = {critical: 2, high: 3, medium: 1, low: 2}`,
`priority_counts = {P0: 2, P1: 3, P2: 1, P3: 2}`.

## Test status

- **Typed summary native (12 Dec 2026 19:17 WIB): PASSED** —
  `glm-4.7-flash` emitted a `TriageSummary` passing Pydantic
  validation + grounding guard on attempt 1, no fallback (2.7 s, 675
  tokens; `example-output/typed-summary-proof.json`). First attempt
  that evening failed honestly: thinking tokens ate the 512-token
  budget and content came back empty — see BUILDING_BLOCKS_TESTED §10
  for the benchmark table (offline vs 11 Dec Agent run vs proof runs).
- **Offline core + unit tests (12 Dec 2026): PASSED** — 17/17 tests on
  system Python with **no SDK installed** and again in the project venv
  (SDK present). Covers word-boundary rubric matching (no
  "terror"→"error" false positives), custom `--issues-dir` end to end,
  re-triage dedup (agent retries cannot double-count), approval-deny
  writing nothing (exit 4), and the grounding guard rejecting a summary
  whose counts contradict the report. `--offline` run: 8/8 triaged,
  tool calls 1/8/1, ~0.01 s, counts unchanged from the model run.
- **Direct tool test (11 Dec 2026): PASSED** — load 8 issues; all 8
  triaged correctly; report written with the expected counts above.
  Two runs (A/B) byte-identical except the `generated_utc` timestamp.
- **Agent + echo provider (11 Dec 2026): PARTIAL** — the tools ARE invoked
  (verified via the echo completer debug log), but the runtime's closure
  judge cannot verify the turn without a real model, so the turn is marked
  unverified and the report is not written by the Agent path. See
  `WHAT_WE_LEARNED.md` for the exact finding. The deterministic tools +
  fallback still produce the correct report when called directly.
- **Agent + local Ollama qwen2.5:0.5b (11 Dec 2026): NOT VIABLE on this
  VM** — a single turn took 229 s (1.5 CPU, no GPU) and ended with
  "[act] repeated identical tool calls detected without reaching a final
  answer": the 0.5B model cannot do the tool loop reliably. 11 turns
  would take ~40 min and still not finish cleanly. Ollama itself works
  (server + model verified); the model is just too small/slow here.
- **Agent + real hosted model (Z.ai glm-4.7-flash): VERIFIED 11 Dec 2026
  18:17 WIB** — 8/8 issues triaged, counts match the expected values
  above, tool calls `load_issues: 1, triage_issue: 8, write_report: 1`,
  total ~22 min (1,319.6 s, free-tier rate-limit pacing included).
  Proof: `out/run_log.json` (+ curated copy in `example-output/`).
  Honest caveat: the typed summary failed validation in this run, so
  the summary came from the deterministic fallback
  (`typed_summary_ok: false` in the run log) — the report itself was
  written by the `write_report` tool call. Demo video
  (`demo-video/triage-minion-demo.mp4`, 2 min 52 s) was recorded from
  this run.
- **Deterministic fallbacks (in `main.py`, logged when used):** (1) if
  the agent turn never calls `write_report`, the report is written
  directly by calling the tool function; (2) if the typed summary
  fails validation / times out / the provider errors, the summary is
  rebuilt deterministically from the report JSON. Both paths are
  printed to stdout, so a run log never hides which path produced the
  output.

## Docs used

- OpenMinion docs: https://www.openminion.com/docs/
- Quickstart (programmatic): https://www.openminion.com/docs/getting-started/quickstart-programmatic/
- API reference: https://www.openminion.com/docs/reference/openminion-api/
- GitHub: https://github.com/OpenMinion/openminion
- Cortensor Hackathon #5 docs: https://docs-v2.cortensor.network/ecosystem/hackathon-5/
- DoraHacks page: https://dorahacks.io/hackathon/2418/detail
