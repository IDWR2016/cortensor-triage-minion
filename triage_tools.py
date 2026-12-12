"""Triage Minion tools: deterministic, stdlib-only issue triage.

These are the model-callable tools exposed to the OpenMinion Agent.
They do the real, measurable work: load issues, triage each one against a
public rubric, and write a structured report. No network, no API keys.

The tools share one in-memory STATE dict (application-owned state):
load_issues fills it, triage_issue appends decisions, write_report
consumes it. This keeps the workflow reproducible and testable.

The OpenMinion SDK is optional for the deterministic core: if it is not
installed, a no-op ``tool`` decorator keeps the rubric and tools importable
so judges can run the offline path and the unit tests with zero installs.
When the SDK is present the real ``@tool`` registration is used unchanged.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone

try:
    from openminion import tool

    SDK_AVAILABLE = True
except ImportError:  # offline / test environment without the SDK
    SDK_AVAILABLE = False

    def tool(*_args, **_kwargs):
        def _wrap(fn):
            return fn

        return _wrap


STATE: dict = {"issues": [], "decisions": [], "tool_calls": {}}


def reset_state() -> None:
    """Clear shared state (tests and repeated offline runs)."""
    STATE["issues"] = []
    STATE["decisions"] = []
    STATE["tool_calls"] = {}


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
    ("api", ["api", "endpoint", "schema", "sdk"]),
    ("ui", ["ui", "button", "layout", "render", "screen", "click"]),
    ("core", ["crash", "core", "engine", "runtime", "startup", "import"]),
]

PRIORITY = {"critical": "P0", "high": "P1", "medium": "P2", "low": "P3"}

# Suggested first-response window per priority (the actionable output).
SLA = {"P0": "fix or mitigate today", "P1": "schedule this sprint",
       "P2": "backlog, next planning", "P3": "batch with docs/cosmetic fixes"}


def _match(text: str, keywords: list[str]) -> str | None:
    """Word-boundary keyword match.

    Substring matching misfires: "terror" contains "error", "author"
    contains "auth", "crashes" should still hit "crash" via the optional
    plural/verb suffix. Boundaries keep the rubric honest and explainable.
    """
    lowered = text.lower()
    for kw in keywords:
        if re.search(r"\b" + re.escape(kw) + r"(?:e?s|ed|ing)?\b", lowered):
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
    if hit and area_hit:
        reason = (f"matched keyword '{hit}' -> severity {severity}; "
                  f"area '{area}' via '{area_hit}'.")
    elif hit:
        reason = (f"matched keyword '{hit}' -> severity {severity}; "
                  f"no area keyword matched -> area 'general'.")
    else:
        reason = "no rubric keyword matched; default low/general."
    return {
        "severity": severity,
        "priority": PRIORITY[severity],
        "area": area,
        "reason": reason,
        "matched_keyword": hit,
        "suggested_action": SLA[PRIORITY[severity]],
    }


# --- Model-callable tools ---------------------------------------------------

@tool(min_scope="READ_ONLY", idempotent=True)
def load_issues(issues_dir: str = "issues") -> str:
    """Load every issue JSON file from the issues directory.

    Returns a compact JSON list with id, title, labels for each issue.
    The full body is kept in STATE so triage_issue never re-reads a
    hardcoded path (custom --issues-dir works end to end).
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
            "body": data.get("body", ""),
            "labels": data.get("labels", []),
        })
    STATE["issues"] = found
    STATE["decisions"] = []
    public = [{k: i[k] for k in ("id", "title", "labels")} for i in found]
    return json.dumps({"loaded": len(found), "issues": public})


@tool(min_scope="READ_ONLY", idempotent=True)
def triage_issue(issue_id: str) -> str:
    """Triage one loaded issue against the public rubric.

    Idempotent: re-triaging the same issue replaces its decision instead
    of appending a duplicate, so counts can never double-count a retry
    (the Agent loop retries steps on provider rate limits).
    Returns the severity, priority, area, and reason for that issue.
    """
    _count("triage_issue")
    issue = next((i for i in STATE["issues"] if i["id"] == issue_id), None)
    if issue is None:
        return json.dumps({"error": f"issue {issue_id} not loaded"})
    decision = triage_rubric(
        issue.get("title", ""), issue.get("body", ""), issue.get("labels", [])
    )
    decision["id"] = issue_id
    decision["title"] = issue.get("title", "")
    STATE["decisions"] = [
        d for d in STATE["decisions"] if d["id"] != issue_id
    ] + [decision]
    return json.dumps(decision)


@tool(min_scope="WRITE", idempotent=False)
def write_report(out_dir: str = "out") -> str:
    """Write the triage report (Markdown + JSON) from all decisions so far.

    Returns the report paths and the severity/priority/area counts.
    """
    _count("write_report")
    os.makedirs(out_dir, exist_ok=True)
    decisions = sorted(STATE["decisions"], key=lambda x: (x["priority"], x["id"]))
    sev_counts: dict[str, int] = {}
    pri_counts: dict[str, int] = {}
    area_counts: dict[str, int] = {}
    for d in decisions:
        sev_counts[d["severity"]] = sev_counts.get(d["severity"], 0) + 1
        pri_counts[d["priority"]] = pri_counts.get(d["priority"], 0) + 1
        area_counts[d["area"]] = area_counts.get(d["area"], 0) + 1
    action_queue = [
        {"id": d["id"], "priority": d["priority"], "area": d["area"],
         "action": d["suggested_action"]}
        for d in decisions
    ]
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
    md_lines += ["", "## Area", ""]
    for area in sorted(area_counts):
        md_lines.append(f"- {area}: {area_counts[area]}")
    md_lines += ["", "## Action queue (do these first)", ""]
    for item in action_queue:
        md_lines.append(
            f"- [{item['priority']}] {item['id']} ({item['area']}): {item['action']}"
        )
    md_lines += ["", "## Decisions", ""]
    for d in decisions:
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
            {"generated_utc": stamp, "rubric": rubric_version(),
             "decisions": decisions, "severity_counts": sev_counts,
             "priority_counts": pri_counts, "area_counts": area_counts,
             "action_queue": action_queue},
            f, indent=2,
        )
    return json.dumps({
        "markdown": md_path, "json": json_path,
        "triaged": len(decisions),
        "severity_counts": sev_counts, "priority_counts": pri_counts,
        "area_counts": area_counts,
    })


# --- Helpers for the application layer --------------------------------------

def rubric_version() -> str:
    """Public rubric version, recorded in the run log."""
    return "triage-rubric-v1"


def list_issue_ids(issues_dir: str = "issues") -> list[str]:
    """Issue ids on disk, sorted. Used by the CLI to drive the triage loop."""
    ids = []
    for name in sorted(os.listdir(issues_dir)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(issues_dir, name), encoding="utf-8") as f:
            ids.append(json.load(f).get("id", name[:-5]))
    return sorted(ids)
