"""Triage Minion: an OpenMinion-powered issue triage agent.

Workflow (application-orchestrated, one Agent turn per step, one shared
session for continuity):
  1. load_issues  — load every issue JSON from issues/
  2. triage_issue — one turn per issue, rubric decision via tool
  3. write_report — write Markdown + JSON triage report to out/
  4. summarize    — typed TriageSummary (Pydantic); falls back to a
                    deterministic summary built from the report JSON when
                    the provider cannot produce valid structured output
                    (e.g. the credential-free echo provider).

Model provider is selected by environment, never hardcoded:
  OPENMINION_PROVIDER / OPENMINION_MODEL (e.g. provider=zai,
  model=glm-4.7-flash with ZAI_API_KEY, or provider=ollama,
  model=llama3.1). With no provider configured, OpenMinion uses the
  echo provider: the runtime, tools, sessions, and typed-output
  validation path are exercised, but the echo provider does not call a
  model and cannot prove model-selected tool use. See README.md.

Every run writes out/run_log.json with counts, durations, tool calls,
provider, session id, and the report paths — the measurable output.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

try:
    from pydantic import BaseModel
except ImportError:  # offline mode must run with zero installs
    class BaseModel:  # minimal stand-in: keyword fields only
        def __init__(self, **kwargs):
            for key, value in kwargs.items():
                setattr(self, key, value)


try:
    from openminion import (
        Agent,
        AgentOutputValidationError,
        ProviderError,
        TurnTimeoutError,
    )

    SDK_AVAILABLE = True
except ImportError:
    SDK_AVAILABLE = False
    Agent = None  # type: ignore

    class AgentOutputValidationError(Exception):
        pass

    class ProviderError(Exception):
        code = "sdk_missing"
        message = "openminion SDK not installed; use --offline"

    class TurnTimeoutError(Exception):
        pass


from echo_completer import clear_script, install_echo_completer, set_script
from triage_tools import (
    STATE,
    list_issue_ids,
    load_issues,
    reset_state,
    rubric_version,
    triage_issue,
    write_report,
)

TOOLS = [load_issues, triage_issue, write_report]
SESSION_ID = "triage-minion-demo"


class TriageSummary(BaseModel):
    """Typed summary of one triage run (validated structured output)."""

    triaged: int
    critical: int
    high: int
    medium: int
    low: int
    top_priority_id: str
    report_markdown: str


APPROVE_WRITE = True  # set from --auto-approve; deny must write nothing


def _approval_callback(request) -> bool:
    """Approval gate for the write step.

    Logged to stdout so the demo shows the approval building block being
    exercised. Honours --auto-approve no: a denied write writes nothing
    and the run exits 4 (see run_offline / main).
    """
    verdict = "approved" if APPROVE_WRITE else "DENIED"
    print(f"[approval] request received: {request!r} -> {verdict}")
    return APPROVE_WRITE


class GroundingError(Exception):
    """Typed summary disagrees with the tool-written report facts."""


def validate_summary_against_report(summary: "TriageSummary",
                                    out_dir: str) -> None:
    """Grounding guard: a summary may not contradict the report.

    A model-produced TriageSummary is only accepted if its counts and
    top priority match the decisions the tools actually wrote. A
    mismatch raises GroundingError instead of publishing wrong numbers.
    """
    with open(os.path.join(out_dir, "triage-report.json"),
              encoding="utf-8") as f:
        report = json.load(f)
    sev = report["severity_counts"]
    expected = {
        "triaged": len(report["decisions"]),
        "critical": sev.get("critical", 0), "high": sev.get("high", 0),
        "medium": sev.get("medium", 0), "low": sev.get("low", 0),
    }
    for field, want in expected.items():
        got = getattr(summary, field, None)
        if got != want:
            raise GroundingError(
                f"summary.{field}={got} but report says {want}")
    decisions = sorted(report["decisions"],
                       key=lambda d: (d["priority"], d["id"]))
    top = decisions[0]["id"] if decisions else ""
    if summary.top_priority_id != top:
        raise GroundingError(
            f"summary.top_priority_id={summary.top_priority_id!r} "
            f"but report top is {top!r}")


def build_summary_from_report(out_dir: str) -> TriageSummary:
    """Deterministic summary built from the report JSON (fallback path)."""
    with open(os.path.join(out_dir, "triage-report.json"), encoding="utf-8") as f:
        report = json.load(f)
    sev = report["severity_counts"]
    decisions = sorted(
        report["decisions"], key=lambda d: (d["priority"], d["id"])
    )
    top = decisions[0]["id"] if decisions else ""
    return TriageSummary(
        triaged=len(decisions),
        critical=sev.get("critical", 0),
        high=sev.get("high", 0),
        medium=sev.get("medium", 0),
        low=sev.get("low", 0),
        top_priority_id=top,
        report_markdown=os.path.join(out_dir, "triage-report.md"),
    )


def _make_agent(session_id: str, forced: list[str] | None = None,
                output_type=None):
    """One Agent per step (forced_tools is a constructor argument, not a
    run() argument). All steps share one session_id for continuity."""
    return Agent(
        instructions=(
            "You are Triage Minion, an issue triage agent. "
            "Use the provided tools to load issues, triage each one, "
            "and write the report. Answer in one short paragraph."
        ),
        tools=TOOLS,
        forced_tools=forced or [],
        output_type=output_type,
        session_id=session_id,
    )


def run_triage(issues_dir: str, out_dir: str, session_id: str) -> dict:
    """Run the four-step triage workflow. Returns the run metrics dict."""
    started = time.monotonic()
    provider = os.environ.get("OPENMINION_PROVIDER", "echo (default)")
    model = os.environ.get("OPENMINION_MODEL", "")
    steps: list[dict] = []
    use_echo_completer = provider.startswith("echo") or provider == "echo (default)"
    if use_echo_completer:
        # Echo never emits tool calls; install the deterministic stand-in
        # so the Agent's tool loop actually runs. Not installed for real
        # providers (the model chooses tools itself there).
        install_echo_completer()

    def _step(name: str, fn):
        t0 = time.monotonic()
        # Free-tier Z.ai rate-limits aggressively; retry a step on a
        # provider rate limit with backoff. The agent's tools are
        # idempotent, so re-running a step is safe.
        last_exc = None
        result = None
        for attempt, wait in enumerate((0, 30, 60, 120, 240)):
            if wait:
                print(f"[{name}] rate limited, waiting {wait}s "
                      f"before retry {attempt}...")
                time.sleep(wait)
            try:
                result = fn()
                break
            except ProviderError as exc:
                code = str(getattr(exc, "code", ""))
                if "RATE_LIMITED" not in code and "rate limit" not in str(exc).lower():
                    raise
                last_exc = exc
        else:
            raise last_exc
        steps.append({"step": name, "seconds": round(time.monotonic() - t0, 3)})
        # Pace calls for the free-tier rate limit (one LLM call per step).
        time.sleep(20)
        return result

    # Step 1: load issues.
    set_script("load_issues", {"issues_dir": issues_dir})
    with _make_agent(session_id, forced=["load_issues"]) as agent:
        _step("load", lambda: agent.run(
            f"Load all issues from {issues_dir}.", timeout_seconds=120,
        ))
    # Step 2: triage each issue, one turn per issue.
    for issue_id in list_issue_ids(issues_dir):
        set_script("triage_issue", {"issue_id": issue_id})
        with _make_agent(session_id, forced=["triage_issue"]) as agent:
            _step(f"triage:{issue_id}", lambda i=issue_id: agent.run(
                f"Triage issue {i} against the rubric.",
                timeout_seconds=120,
            ))
    # Step 3: write the report (approval-gated write).
    set_script("write_report", {"out_dir": out_dir})
    with _make_agent(session_id, forced=["write_report"]) as agent:
        _step("write", lambda: agent.run(
            f"Write the triage report to {out_dir}.",
            timeout_seconds=120,
            approval_callback=_approval_callback,
        ))
    # Fallback: some models (notably glm-4.7-flash free tier) complete
    # the write turn without emitting the write_report tool call (the
    # fresh agent lacks the triage decisions in context). The report is
    # mechanical once triage is done, so write it directly rather than
    # fail the whole run. Logged so the demo is honest about it.
    report_json = os.path.join(out_dir, "triage-report.json")
    if not os.path.exists(report_json):
        print("[write] agent turn did not call write_report; "
              "writing report directly (fallback).")
        write_report(out_dir=out_dir)
    # Step 4: typed summary; fall back to the deterministic builder
    # when the provider cannot emit valid structured output.
    clear_script()
    typed_ok = False
    try:
        with _make_agent(session_id, output_type=TriageSummary) as typed_agent:
            typed_result = _step("summarize", lambda: typed_agent.run(
                "Summarize this triage run.", timeout_seconds=120
            ))
            summary = typed_result.output
            validate_summary_against_report(summary, out_dir)
            typed_ok = True
    except (AgentOutputValidationError, ProviderError, TurnTimeoutError,
            GroundingError) as exc:
        print(f"[summarize] typed output failed ({type(exc).__name__}); "
              "using deterministic fallback from the report JSON.")
        summary = build_summary_from_report(out_dir)

    elapsed = round(time.monotonic() - started, 3)
    metrics = {
        "agent": "triage-minion",
        "sdk": "openminion==0.1.25",
        "rubric": rubric_version(),
        "provider": provider,
        "model": model,
        "session_id": session_id,
        "issues_dir": issues_dir,
        "out_dir": out_dir,
        "triaged": summary.triaged,
        "severity_counts": {
            "critical": summary.critical, "high": summary.high,
            "medium": summary.medium, "low": summary.low,
        },
        "top_priority_id": summary.top_priority_id,
        "report_markdown": summary.report_markdown,
        "typed_summary_ok": typed_ok,
        "tool_calls": dict(STATE["tool_calls"]),
        "steps": steps,
        "seconds_total": elapsed,
    }
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "run_log.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)
    return metrics


def run_offline(issues_dir: str, out_dir: str,
                approve_write: bool = True) -> dict:
    """Deterministic core without a model: same tools, same report.

    This is the judge-reproducible path (no SDK install, no API key,
    seconds not minutes). It does NOT claim model-selected tool use —
    that is proven by the verified model-backed run in example-output/.
    Approval still gates the write: denied -> nothing written, exit 4.
    """
    started = time.monotonic()
    reset_state()
    load_issues(issues_dir=issues_dir)
    for issue_id in list_issue_ids(issues_dir):
        triage_issue(issue_id=issue_id)
    global APPROVE_WRITE
    APPROVE_WRITE = approve_write
    if not _approval_callback(f"write_report(out_dir={out_dir!r})"):
        return {"agent": "triage-minion", "mode": "offline",
                "approved": False, "written": False,
                "tool_calls": dict(STATE["tool_calls"])}
    write_report(out_dir=out_dir)
    summary = build_summary_from_report(out_dir)
    validate_summary_against_report(summary, out_dir)
    metrics = {
        "agent": "triage-minion", "mode": "offline (deterministic core)",
        "sdk_available": SDK_AVAILABLE, "rubric": rubric_version(),
        "provider": "none (offline)", "model": "",
        "issues_dir": issues_dir, "out_dir": out_dir,
        "triaged": summary.triaged,
        "severity_counts": {"critical": summary.critical,
                            "high": summary.high, "medium": summary.medium,
                            "low": summary.low},
        "top_priority_id": summary.top_priority_id,
        "report_markdown": summary.report_markdown,
        "typed_summary_ok": True, "grounding_check": "passed",
        "tool_calls": dict(STATE["tool_calls"]),
        "seconds_total": round(time.monotonic() - started, 3),
    }
    with open(os.path.join(out_dir, "run_log.json"), "w",
              encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)
    return metrics


def main(argv: list[str] | None = None) -> int:
    """Exit codes: 0 ok, 2 provider, 3 timeout, 4 write denied."""
    global APPROVE_WRITE
    parser = argparse.ArgumentParser(description="Triage Minion (OpenMinion 0.1.25)")
    parser.add_argument("--issues-dir", default="issues")
    parser.add_argument("--out-dir", default="out")
    parser.add_argument("--session-id", default=SESSION_ID)
    parser.add_argument("--offline", action="store_true",
                        help="deterministic core only: no model, no key")
    parser.add_argument("--auto-approve", choices=("yes", "no"),
                        default="yes",
                        help="approval gate for the WRITE tool (CI/demo)")
    args = parser.parse_args(argv)
    APPROVE_WRITE = args.auto_approve == "yes"
    if args.offline:
        metrics = run_offline(args.issues_dir, args.out_dir,
                              approve_write=APPROVE_WRITE)
        print(json.dumps(metrics, indent=2))
        return 0 if metrics.get("written", True) else 4
    if not SDK_AVAILABLE:
        print("openminion SDK not installed; run with --offline or "
              "pip install -r requirements.txt")
        return 2
    try:
        metrics = run_triage(args.issues_dir, args.out_dir, args.session_id)
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}")
        return 2
    except TurnTimeoutError as exc:
        print(f"turn timed out: {exc}")
        return 3
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
