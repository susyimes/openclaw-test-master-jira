from __future__ import annotations

import argparse
import json
import os
import unittest
from pathlib import Path

from openclaw_test_master_jira.adf import build_comment_payload
from openclaw_test_master_jira.classifier import classify_issue, issue_to_view
from openclaw_test_master_jira.config import load_settings
from openclaw_test_master_jira.generator import generate_test_cases
from openclaw_test_master_jira.jira import parse_issue_url


FIXTURES = Path(__file__).parent / "fixtures"


class JiraPackageSmokeTest(unittest.TestCase):
    def test_mocked_requirement_flow_without_live_jira(self) -> None:
        issue_ref = parse_issue_url("https://jira.example.test/browse/PROJ-123?focusedCommentId=1")
        self.assertEqual(issue_ref.key, "PROJ-123")
        self.assertEqual(issue_ref.base_url, "https://jira.example.test")

        issue = json.loads((FIXTURES / "requirement_issue.json").read_text(encoding="utf-8"))
        classification = classify_issue(issue)
        self.assertTrue(classification.accepted)
        self.assertIn("issue_type:Story", classification.reasons)

        cases = generate_test_cases(issue, classification)
        self.assertGreaterEqual(len(cases), 1)
        self.assertEqual(cases[0]["id"], "TC-PROJ-123-001")
        self.assertIn("registered email", json.dumps(cases, ensure_ascii=False))

        view = issue_to_view(issue)
        payload = build_comment_payload(view.key, view.summary, classification, cases)
        self.assertEqual(payload["body"]["type"], "doc")
        self.assertEqual(payload["body"]["version"], 1)
        payload_text = json.dumps(payload, ensure_ascii=False)
        self.assertIn("TC-PROJ-123-001", payload_text)
        self.assertIn("OpenClaw Test Master generated", payload_text)

    def test_secret_source_report_is_redacted(self) -> None:
        old_token = os.environ.get("JIRA_API_TOKEN")
        old_email = os.environ.get("JIRA_EMAIL")
        old_base = os.environ.get("JIRA_BASE_URL")
        try:
            os.environ["JIRA_API_TOKEN"] = "unit-test-secret-token"
            os.environ["JIRA_EMAIL"] = "tester@example.test"
            os.environ["JIRA_BASE_URL"] = "https://jira.example.test"
            args = argparse.Namespace(
                config=None,
                base_url=None,
                email=None,
                api_token_env=None,
                credential_file=None,
            )
            settings = load_settings(args)
            self.assertEqual(settings.token, "unit-test-secret-token")
            report = json.dumps(settings.redacted_report(), ensure_ascii=False)
            self.assertIn("<redacted>", report)
            self.assertIn("JIRA_API_TOKEN", report)
            self.assertNotIn("unit-test-secret-token", report)
        finally:
            _restore_env("JIRA_API_TOKEN", old_token)
            _restore_env("JIRA_EMAIL", old_email)
            _restore_env("JIRA_BASE_URL", old_base)


def _restore_env(name: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


if __name__ == "__main__":
    unittest.main()
