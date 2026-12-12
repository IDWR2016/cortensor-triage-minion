#!/usr/bin/env python3
"""Before vs after: naive substring regex vs the hybrid rubric.

Reproduces the three ambiguous-issue examples in README.md
("Before vs After"). Stdlib only, no SDK, no network:

    python3 scripts/before_after.py

"Before" = a typical quick script: plain substring search over the
same keyword lists, first keyword in text order wins. It has no word
boundaries and no severity precedence, so "terror" hits "error",
"author" hits "auth", and a low-severity word early in the text
masks a critical one later.

"After" = triage_tools.triage_rubric (word-boundary matching +
severity-ordered precedence + an auditable reason). In the full
agent the model only orchestrates tools and emits the typed summary,
which the grounding guard checks against the tool-written report —
so a hallucinated count cannot publish (see README).
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from triage_tools import AREA_RULES, SEVERITY_RULES, triage_rubric

CASES = [
    ("A. Substring trap (cosmetic, looks scary)",
     "Author profile: terror-themed banner slightly off-center",
     "Cosmetic only. The author page banner art says 'terror night'; "
     "everything works.",
     ["ui"]),
    ("B. Low word first, critical problem second",
     "Nit in the dialog, but the app crashes on startup",
     "Small nit, but the real problem: the app crashes and is "
     "unrecoverable for users.",
     ["bug"]),
    ("C. Feature wording hiding a security hole",
     "Add support for longer sessions: expired tokens still accepted",
     "Enhancement request, but expired auth tokens are still "
     "accepted - a security vulnerability.",
     ["enhancement"]),
]


def naive_regex(title, body, labels):
    """Pure substring search; first keyword in text order wins."""
    text = f"{title}\n{body}\n{' '.join(labels)}".lower()
    best = None
    for severity, keywords in SEVERITY_RULES:
        for kw in keywords:
            i = text.find(kw)
            if i >= 0 and (best is None or i < best[0]):
                best = (i, severity, kw)
    area_best = None
    for name, keywords in AREA_RULES:
        for kw in keywords:
            i = text.find(kw)
            if i >= 0 and (area_best is None or i < area_best[0]):
                area_best = (i, name, kw)
    return {
        "severity": best[1] if best else "low",
        "matched": best[2] if best else None,
        "area": area_best[1] if area_best else "general",
        "area_keyword": area_best[2] if area_best else None,
    }


def main():
    for name, title, body, labels in CASES:
        print(name)
        print(f"  issue : {title}")
        print(f"  before: {json.dumps(naive_regex(title, body, labels))}")
        print(f"  after : {json.dumps(triage_rubric(title, body, labels))}")


if __name__ == "__main__":
    main()
