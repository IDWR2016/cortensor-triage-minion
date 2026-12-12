#!/usr/bin/env python3
"""Prove the typed TriageSummary path succeeds natively on a real model.

Why this exists: the full OpenMinion run needs a raw ZAI_API_KEY in the
environment (the SDK provider reads it). Where only a credential-
surrogate helper is available, the full Agent path cannot be re-run,
but the exact step that failed on 11 Dec 2026 — model emits a typed
TriageSummary that passes Pydantic validation + the grounding guard —
can be proven directly against the same model with the same prompt,
schema, retry, and validation code as main.py (imported, not copied).

Transport, in order:
  1. ZAI_API_KEY env var (what judges use; key is never printed/stored)
  2. a local credential-surrogate helper, if present on this machine
     (~/workspace/custom-connectors/custom.zai/bin/zai_chat.py pattern:
     a surrogate swapped server-side; no key in this process)

Usage:
  ZAI_API_KEY=... python3 scripts/typed_summary_proof.py
  python3 scripts/typed_summary_proof.py --out-dir example-output

Writes example-output/typed-summary-proof.json (timestamp WIB, model,
latency, token usage, attempts, validation errors, summary) and exits
0 only if typed_summary_ok is true. A failed run still writes its log
— proof is never faked.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import main as triage_main  # noqa: E402

ENDPOINT = "https://api.z.ai/api/paas/v4/chat/completions"
MODEL = os.environ.get("OPENMINION_MODEL", "glm-4.7-flash")
WIB = timezone(timedelta(hours=7))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def _post(body: dict, headers: dict, use_surrogate: bool) -> dict:
    request = urllib.request.Request(
        ENDPOINT, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST")
    if use_surrogate:
        sys.path.insert(
            0, "/opt/muse/skills/custom-connector-setup/bin")
        from dynamic_credentials import (  # noqa: E402
            add_surrogate_to_request, read_json_response)
        add_surrogate_to_request(request, "custom.zai",
                                 allowed_hosts=["api.z.ai"])
        with urllib.request.build_opener(NoRedirect()).open(
                request, timeout=120) as response:
            return read_json_response(response)
    with urllib.request.build_opener(NoRedirect()).open(
            request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def chat(prompt: str, stats: dict) -> str:
    """One chat completion; JSON response_format, 429 backoff.

    Records latency/token usage into stats. Raises on final failure.
    """
    api_key = os.environ.get("ZAI_API_KEY", "")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        # glm-4.7-flash is a thinking model: at max_tokens=512 its
        # reasoning ate the whole budget and content came back empty
        # (first proof attempt, 12 Dec 2026). Disable thinking and
        # leave headroom; both fields are dropped on HTTP 400.
        "max_tokens": 2048,
        "temperature": 0,
        "thinking": {"type": "disabled"},
        # JSON mode when the provider supports it; dropped on HTTP 400.
        "response_format": {"type": "json_object"},
    }
    last_exc = None
    for wait in (0, 5, 15, 30, 60):
        if wait:
            print(f"[proof] rate limited, waiting {wait}s...")
            stats["http_retries"] = stats.get("http_retries", 0) + 1
            time.sleep(wait)
        started = time.monotonic()
        try:
            result = _post(body, headers, use_surrogate=not api_key)
            break
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code == 400 and ("response_format" in body
                                    or "thinking" in body):
                dropped = [k for k in ("response_format", "thinking")
                           if body.pop(k, None) is not None]
                print(f"[proof] provider rejected {dropped}; "
                      "retrying without")
                stats["response_format"] = "unsupported (dropped)"
                continue
            if exc.code != 429:
                raise
    else:
        raise last_exc
    stats["latency_seconds"] = round(
        stats.get("latency_seconds", 0) + time.monotonic() - started, 3)
    usage = result.get("usage") or {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        if isinstance(usage.get(key), int):
            stats[key] = stats.get(key, 0) + usage[key]
    stats.setdefault("response_format", "json_object")
    return result["choices"][0]["message"]["content"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default="example-output",
                        help="dir holding triage-report.json (grounding)")
    parser.add_argument("--proof-file",
                        default="example-output/typed-summary-proof.json")
    args = parser.parse_args()

    stats: dict = {}
    started = time.monotonic()
    typed = triage_main.request_typed_summary(
        lambda prompt, attempt: chat(prompt, stats), args.out_dir)
    summary = typed["summary"]
    proof = {
        "proof": "typed TriageSummary native on a real model "
                 "(same prompt/schema/retry/validation as main.py)",
        "timestamp_wib": datetime.now(WIB).isoformat(timespec="seconds"),
        "provider": "zai (OpenAI-compatible endpoint)",
        "model": MODEL,
        "transport": ("ZAI_API_KEY env" if os.environ.get("ZAI_API_KEY")
                      else "credential surrogate helper (no key in process)"),
        "typed_summary_ok": typed["typed_summary_ok"],
        "typed_attempts": typed["typed_attempts"],
        "validation_errors": typed["validation_errors"],
        "grounding_check": "passed" if typed["typed_summary_ok"] else "n/a",
        "latency_seconds_total": round(time.monotonic() - started, 3),
        "api_latency_seconds": stats.get("latency_seconds"),
        "http_retries_429": stats.get("http_retries", 0),
        "response_format": stats.get("response_format"),
        "token_usage": {k: stats[k] for k in
                        ("prompt_tokens", "completion_tokens",
                         "total_tokens") if k in stats},
        "summary": ({f: getattr(summary, f) for f in
                     ("triaged", "critical", "high", "medium", "low",
                      "top_priority_id", "report_markdown")}
                    if summary else None),
        "fallback_used": summary is None,
    }
    os.makedirs(os.path.dirname(args.proof_file) or ".", exist_ok=True)
    with open(args.proof_file, "w", encoding="utf-8") as f:
        json.dump(proof, f, indent=2)
    print(json.dumps(proof, indent=2))
    return 0 if proof["typed_summary_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
