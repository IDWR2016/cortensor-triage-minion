"""Offline unit tests: stdlib only, no SDK, no model, no network.

Run:  python3 -m unittest test_triage -v
"""

import json
import os
import tempfile
import unittest

import main
import triage_tools as t


class RubricTests(unittest.TestCase):
    def test_critical_security(self):
        d = t.triage_rubric("Security breach", "exploit found", [])
        self.assertEqual((d["severity"], d["priority"], d["area"]),
                         ("critical", "P0", "security"))

    def test_word_boundary_no_false_positive(self):
        # "terror" contains "error"; "author" contains "auth".
        d = t.triage_rubric("Author page wording", "terror of typos", [])
        self.assertNotEqual(d["severity"], "high")
        self.assertNotEqual(d["area"], "security")

    def test_plural_suffix_matches(self):
        d = t.triage_rubric("App crashes", "", [])
        self.assertEqual(d["severity"], "critical")

    def test_default_low_general(self):
        d = t.triage_rubric("Hello", "nice project", [])
        self.assertEqual((d["severity"], d["area"]), ("low", "general"))
        self.assertIsNone(d["matched_keyword"])

    def test_every_decision_has_action(self):
        d = t.triage_rubric("Typo in docs", "", [])
        self.assertTrue(d["suggested_action"])


class ToolTests(unittest.TestCase):
    def setUp(self):
        t.reset_state()
        self.tmp = tempfile.TemporaryDirectory()
        self.issues = os.path.join(self.tmp.name, "custom-issues")
        os.makedirs(self.issues)
        for issue in (
            {"id": "a-1", "title": "Crash on startup", "body": "crash",
             "labels": ["bug"]},
            {"id": "a-2", "title": "Typo in README", "body": "docs typo",
             "labels": ["docs"]},
        ):
            with open(os.path.join(self.issues, issue["id"] + ".json"),
                      "w", encoding="utf-8") as f:
                json.dump(issue, f)

    def tearDown(self):
        self.tmp.cleanup()

    def test_custom_issues_dir_end_to_end(self):
        # Regression: triage_issue used to re-read hardcoded "issues/".
        t.load_issues(issues_dir=self.issues)
        out = json.loads(t.triage_issue(issue_id="a-1"))
        self.assertEqual(out["severity"], "critical")

    def test_retriage_does_not_double_count(self):
        t.load_issues(issues_dir=self.issues)
        t.triage_issue(issue_id="a-1")
        t.triage_issue(issue_id="a-1")  # agent retry after rate limit
        t.triage_issue(issue_id="a-2")
        result = json.loads(t.write_report(
            out_dir=os.path.join(self.tmp.name, "out")))
        self.assertEqual(result["triaged"], 2)
        self.assertEqual(result["severity_counts"],
                         {"critical": 1, "low": 1})

    def test_unknown_issue_is_error_not_crash(self):
        t.load_issues(issues_dir=self.issues)
        self.assertIn("error", json.loads(t.triage_issue(issue_id="nope")))

    def test_report_has_action_queue_and_areas(self):
        t.load_issues(issues_dir=self.issues)
        for iid in t.list_issue_ids(self.issues):
            t.triage_issue(issue_id=iid)
        out_dir = os.path.join(self.tmp.name, "out")
        t.write_report(out_dir=out_dir)
        with open(os.path.join(out_dir, "triage-report.json"),
                  encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["action_queue"][0]["id"], "a-1")
        self.assertEqual(report["area_counts"], {"core": 1, "docs": 1})


class OfflineRunTests(unittest.TestCase):
    def test_sample_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            metrics = main.run_offline("issues", tmp)
            self.assertEqual(metrics["severity_counts"],
                             {"critical": 2, "high": 3, "medium": 1,
                              "low": 2})
            self.assertEqual(metrics["tool_calls"],
                             {"load_issues": 1, "triage_issue": 8,
                              "write_report": 1})
            self.assertEqual(metrics["grounding_check"], "passed")

    def test_denied_write_writes_nothing_exit_4(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out")
            code = main.main(["--offline", "--auto-approve", "no",
                              "--out-dir", out])
            self.assertEqual(code, 4)
            self.assertFalse(os.path.exists(
                os.path.join(out, "triage-report.json")))

    def test_grounding_guard_rejects_wrong_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            main.run_offline("issues", tmp)
            bad = main.build_summary_from_report(tmp)
            bad.critical = 99  # model hallucinated a count
            with self.assertRaises(main.GroundingError):
                main.validate_summary_against_report(bad, tmp)


class TypedSummaryTests(unittest.TestCase):
    """Schema prompt + validation-feedback retry (mocked model)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        main.run_offline("issues", self.tmp.name)
        self.good = json.dumps({
            "triaged": 8, "critical": 2, "high": 3, "medium": 1,
            "low": 2, "top_priority_id": "issue-001",
            "report_markdown": os.path.join(self.tmp.name,
                                            "triage-report.md")})

    def tearDown(self):
        self.tmp.cleanup()

    def test_prompt_carries_schema_and_grounding_facts(self):
        prompt = main.build_typed_summary_prompt(self.tmp.name)
        for field in ("triaged", "critical", "high", "medium", "low",
                      "top_priority_id", "report_markdown"):
            self.assertIn(field, prompt)
        self.assertIn('"issue-001"', prompt)      # decisions as facts
        self.assertIn("ONLY the JSON object", prompt)
        retry = main.build_typed_summary_prompt(
            self.tmp.name, previous_error="attempt 1: boom")
        self.assertIn("FAILED validation", retry)
        self.assertIn("attempt 1: boom", retry)

    def test_retry_recovers_from_invalid_json(self):
        replies = iter(["not json at all", self.good])
        prompts = []

        def call(prompt, attempt):
            prompts.append(prompt)
            return next(replies)

        result = main.request_typed_summary(call, self.tmp.name)
        self.assertTrue(result["typed_summary_ok"])
        self.assertEqual(result["typed_attempts"], 2)
        self.assertEqual(len(result["validation_errors"]), 1)
        self.assertIn("FAILED validation", prompts[1])  # error fed back
        self.assertEqual(result["summary"].critical, 2)

    def test_retry_recovers_from_grounding_contradiction(self):
        bad = json.loads(self.good)
        bad["critical"] = 99  # schema-valid but false
        replies = iter([json.dumps(bad), self.good])
        result = main.request_typed_summary(
            lambda prompt, attempt: next(replies), self.tmp.name)
        self.assertTrue(result["typed_summary_ok"])
        self.assertIn("GroundingError", result["validation_errors"][0])

    def test_both_attempts_fail_reports_honestly(self):
        result = main.request_typed_summary(
            lambda prompt, attempt: "{}", self.tmp.name)
        self.assertFalse(result["typed_summary_ok"])
        self.assertIsNone(result["summary"])
        self.assertEqual(result["typed_attempts"], 2)
        self.assertEqual(len(result["validation_errors"]), 2)

    def test_parse_accepts_fenced_json_rejects_wrong_types(self):
        summary = main.parse_typed_summary(f"```json\n{self.good}\n```")
        self.assertEqual(summary.top_priority_id, "issue-001")
        with self.assertRaises(ValueError):
            main.parse_typed_summary('{"triaged": "eight"}')


if __name__ == "__main__":
    unittest.main()
