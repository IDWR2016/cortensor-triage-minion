# For judges — where the evidence is

Cortensor Hackathon #5 rubric, mapped to files you can open. Nothing here
requires trusting our prose: every claim points at a runnable command or
a committed artifact.

| Criterion (weight) | Evidence |
|---|---|
| Working functionality, useful outcome (25%) | `python3 main.py --offline` triages 8 issues in <1 s and writes `out/triage-report.md` with severity/priority/area counts, an **action queue** (P0 first, suggested response window per issue), and a reason per decision. Model-backed run: `example-output/` + README "Test status". |
| Meaningful OpenMinion SDK usage (20%) | `main.py`: `Agent` per step, one shared `session_id`, `forced_tools`, `@tool(min_scope=READ_ONLY/WRITE, idempotent=...)` in `triage_tools.py`, `approval_callback` gating the WRITE tool, typed `TriageSummary` (`output_type`, Pydantic; explicit schema + grounding-facts prompt, 1 validation-feedback retry, native pass in `example-output/typed-summary-proof.json`) with a **grounding guard** — a summary whose counts contradict the tool-written report is rejected, never published. |
| Reproducibility and demo quality (20%) | Zero-install path: `python3 main.py --offline` and `python3 -m unittest test_triage -v` (17 tests, stdlib only, no SDK/key/network). Same input → same report (deterministic rubric `triage-rubric-v1`). Demo video 2 min 52 s narrates the verified real-model run (Z.ai `glm-4.7-flash`, 11 Dec 2026, tool calls 1/8/1 in `out/run_log.json` format). Denied approval writes nothing and exits 4: `python3 main.py --offline --auto-approve no`. |
| Building-block findings (25%) | `BUILDING_BLOCKS_TESTED.md` (what was exercised, incl. echo/closure-judge/Ollama/Z.ai paths) and `WHAT_WE_LEARNED.md` (8 numbered findings with suggested fixes: echo + `forced_tools` silently no-ops, invisible closure judge, `forced_tools` placement trap, background memory-extractor calls, missing submission-repo URL, minimum model size, proxy-env breakage, ignored `OPENMINION_MODEL`). |
| Relevance to Cortensor builder workflows (10%) | Issue triage is one of the hackathon's own suggested builds; the pattern (deterministic tools own the facts, model selects tools, typed summary is grounded against tool output, human approves the write) is the reusable template for release/QA/monitoring agents on swappable inference. |

## Honest limits (so you don't have to find them)

- The rubric is keyword-based and public; it is explainable, not smart.
  A model could re-rank, but then the result would stop being
  reproducible — we chose auditability.
- In the 11 Dec model run the typed summary failed validation and the
  deterministic fallback produced it (`typed_summary_ok: false` is in the
  log, not hidden). Fixed 12 Dec: schema + grounding-facts prompt, one
  validation-feedback retry, native pass proven on `glm-4.7-flash`
  (`example-output/typed-summary-proof.json`); fallback + grounding
  guard remain as the anti-hallucination safety net. Benchmark:
  BUILDING_BLOCKS_TESTED.md §10.
- The echo provider cannot demonstrate the tool loop (finding #1 in
  `WHAT_WE_LEARNED.md`); `--offline` exists so reproduction never
  depends on that path or on a free-tier rate limit.
