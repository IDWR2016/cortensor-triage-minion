"""Triage Minion tools: deterministic, stdlib-only issue triage.

These are the model-callable tools exposed to the OpenMinion Agent.
They do the real, measurable work: load issues, triage each one against a
public rubric, and write a structured report. No network, no API keys.

The tools share one in-memory STATE dict (application-owned state):
load_issues fills it, triage_issue appends decisions, write_report
consumes it. This keeps the workflow reproducible and testable.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone

from openminion import tool

STATE: dict = {"issues": [], "decisions": [], "tool_calls": {}}


def _count(name: str) -> None:
    STATE["tool_calls"][name] = STATE["tool_calls"].get(name, 0) + 1


# --- Deterministic triage rubric (public, versioned) -----------------------

SEVERITY_RULES = [
    ("critical", ["crash", "data loss", "security", "vulnerability", "exploit",
                  "corrupt", "unrecoverable", "breach", "rce", "injection"]),
    ("high", ["broken", "fails", "failure", "error", "exception", "regression",
              "wrong result", "incorrect", "timeout", "slow", "hang", "leak"]),
    ("medium", ["feature", "enhancement", "confusing", "inconsistent",
                "missing", "improve", "support"]),
    ("low", ["typo", "docs", "documentation", "question", "cosmetic", "nit",
             "wording", "example"]),
]

AREA_RULES = [
    ("security", ["security", "vulnerability", "exploit", "breach", "rce",
                  "injection", "auth", "permission"]),
    ("performance", ["slow", "timeout", "hang", "leak", "latency", "memory",
                     "cpu", "performance"]),
    ("docs", ["docs", "documentation", "typo", "wording", "example", "readme"]),
    ("api", ["api", "endpoint", "request", "response", "schema", "sdk"]),
    ("ui", ["ui", "button", "layout", "render", "screen", "click"]),
    ("core", ["crash", "core", "engine", "runtime", "startup", "import"]),
]

PRIORITY = {"critical": "P0", "high": "P1", "medium": "P2", "low": "P3"}


def _match(text: str, keywords: list[str]) -> str | None:
    lowered = text.lower()
    for kw in keywords:
        if kw in lowered:
            return kw
    return None


def triage_rubric(title: str, body: str, labels: list[str]) -> dict:
    """Apply the public rubric to one issue. Pure function, unit-testable."""
    text = f"{title}\n{body}\n{' '.join(labels)}"
    severity = "low"
    hit = None
    for level, keywords in SEVERITY_RULES:
        hit = _match(text, keywords)
        if hit:
            severity = level
            break
    area = "general"
    area_hit = None
    for name, keywords in AREA_RULES:
        area_hit = _match(text, keywords)
        if area_hit:
            area = name
            break
    reason = (
        f"matched keyword '{hit}' -> severity {severity}; "
        f"area '{area}' via '{area_hit}'." if hit else
        "no rubric keyword matched; default low/general."
    )
    return {
        "severity": severity,
        "priority": PRIORITY[severity],
        "area": area,
        "reason": reason,
    }


# --- Model-callable tools ---------------------------------------------------

@tool(min_scope="READ_ONLY", idempotent=True)
def load_issues(issues_dir: str = "issues") -> str:
    """Load every issue JSON file from the issues directory.

    Returns a compact JSON list with id, title, labels for each issue.
    """
    _count("load_issues")
    found = []
    for name in sorted(os.listdir(issues_dir)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(issues_dir, name), encoding="utf-8") as f:
            data = json.load(f)
        found.append({
            "id": data.get("id", name[:-5]),
            "title": data.get("title", ""),
            "labels": data.get("labels", []),
        })
    STATE["issues"] = found
    return json.dumps({"loaded": len(found), "issues": found})


@tool(min_scope="READ_ONLY", idempotent=True)
def triage_issue(issue_id: str) -> str:
    """Triage one loaded issue against the public rubric.

    Returns the severity, priority, area, and reason for that issue.
    """
    _count("triage_issue")
    issue = next((i for i in STATE["issues"] if i["id"] == issue_id), None)
    if issue is None:
        return json.dumps({"error": f"issue {issue_id} not loaded"})
    # Read the full body from disk for the rubric.
    path = os.path.join("issues", f"{issue_id}.json")
    with open(path, encoding="utf-8") as f:
        full = json.load(f)
    decision = triage_rubric(
        full.get("title", ""), full.get("body", ""), full.get("labels", [])
    )
    decision["id"] = issue_id
    decision["title"] = full.get("title", "")
    STATE["decisions"].append(decision)
    return json.dumps(decision)


@tool(min_scope="WRITE", idempotent=False)
def write_report(out_dir: str = "out") -> str:
    """Write the triage report (Markdown + JSON) from all decisions so far.

    Returns the report paths and the severity/priority counts.
    """
    _count("write_report")
    os.makedirs(out_dir, exist_ok=True)
    decisions = STATE["decisions"]
    sev_counts: dict[str, int] = {}
    pri_counts: dict[str, int] = {}
    for d in decisions:
        sev_counts[d["severity"]] = sev_counts.get(d["severity"], 0) + 1
        pri_counts[d["priority"]] = pri_counts.get(d["priority"], 0) + 1
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    md_lines = [
        "# Triage Report",
        "",
        f"Generated: {stamp} (UTC) | Issues triaged: {len(decisions)}",
        "",
        "## Severity",
        "",
    ]
    for sev in ("critical", "high", "medium", "low"):
        md_lines.append(f"- {sev}: {sev_counts.get(sev, 0)}")
    md_lines += ["", "## Priority", ""]
    for pri in ("P0", "P1", "P2", "P3"):
        md_lines.append(f"- {pri}: {pri_counts.get(pri, 0)}")
    md_lines += ["", "## Decisions", ""]
    for d in sorted(decisions, key=lambda x: (x["priority"], x["id"])):
        md_lines.append(
            f"- [{d['priority']}/{d['severity']}] {d['id']}: {d['title']} "
            f"(area: {d['area']}) — {d['reason']}"
        )
    md_path = os.path.join(out_dir, "triage-report.md")
    json_path = os.path.join(out_dir, "triage-report.json")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(
            {"generated_utc": stamp, "decisions": decisions,
             "severity_counts": sev_counts, "priority_counts": pri_counts},
            f, indent=2,
        )
    return json.dumps({
        "markdown": md_path, "json": json_path,
        "triaged": len(decisions),
        "severity_counts": sev_counts, "priority_counts": pri_counts,
    })


# --- Helpers for the application layer --------------------------------------

def rubric_version() -> str:
    """Public rubric version, recorded in the run log."""
    return "triage-rubric-v1"


def list_issue_ids(issues_dir: str = "issues") -> list[str]:
    """Issue ids on disk, sorted. Used by the CLI to drive the triage loop."""
    return sorted(
        name[:-5] for name in os.listdir(issues_dir) if name.endswith(".json")
    )
