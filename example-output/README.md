# Example output

Verified output of the deterministic triage core (offline run,
12 Dec 2026, 8 sample issues), regenerated with:

```bash
python3 main.py --offline --out-dir example-output
```

No SDK, key, or network needed. The Agent path with a real model
produces the same report (verified 11 Dec 2026 with Z.ai
`glm-4.7-flash`; see the main README, "Test status") — offline mode
does not claim model-selected tool use.

- `triage-report.md` — counts, action queue, per-issue reasons.
- `triage-report.json` — structured report (decisions + counts + areas).
- `run_log.json` — run metadata (mode, tool calls, counts, grounding).

Expected counts: severity {critical: 2, high: 3, medium: 1, low: 2},
priority {P0: 2, P1: 3, P2: 1, P3: 2}, tool calls
{load_issues: 1, triage_issue: 8, write_report: 1}.
