from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .adf import build_comment_payload
from .classifier import classify_issue, issue_to_view
from .config import ConfigurationError, load_config_file, load_settings, missing_live_requirements
from .generator import generate_test_cases
from .jira import IssueRef, JiraApiError, JiraClient, JiraUrlError, parse_issue_url


EXIT_SUCCESS = 0
EXIT_ERROR = 1
EXIT_BLOCKER = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate Jira test cases for requirement/story/需求 issues."
    )
    parser.add_argument("--issue-url", help="Jira issue URL to fetch and classify.")
    parser.add_argument("--config", help="Optional JSON config path.")
    parser.add_argument("--base-url", help="Jira API base URL; defaults from URL/config/env.")
    parser.add_argument("--email", help="Jira account email; can also use JIRA_EMAIL.")
    parser.add_argument(
        "--api-token-env",
        help="Name of the environment variable containing the Jira API token.",
    )
    parser.add_argument(
        "--credential-file",
        help="Path to a target-machine credential file containing the Jira API token.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Write a local preview artifact and do not post a Jira comment.",
    )
    parser.add_argument(
        "--preview-dir",
        default="out",
        help="Directory for dry-run preview artifacts. Default: out",
    )
    parser.add_argument(
        "--mock-issue-json",
        help="Offline smoke-test input. Skips Jira API fetch and never posts.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result, exit_code = run(args)
    except Exception as exc:  # pragma: no cover - final safety net
        result = {
            "status": "error",
            "blocker": "unexpected_local_error",
            "message": str(exc),
            "test_cases": [],
        }
        exit_code = EXIT_ERROR
    _emit_json(result)
    return exit_code


def run(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    try:
        issue_ref = parse_issue_url(args.issue_url)
    except JiraUrlError as exc:
        return _blocker("missing_or_invalid_issue_url", str(exc)), EXIT_BLOCKER

    if args.mock_issue_json:
        try:
            load_config_file(args.config)
        except ConfigurationError as exc:
            return _blocker("unsafe_or_invalid_config", str(exc), issue_ref=issue_ref), EXIT_BLOCKER
        settings = None
        settings_report = {
            "base_url": issue_ref.base_url,
            "email": None,
            "credential_source": {
                "kind": "none",
                "source": "mock_issue_json",
                "status": "not_required",
            },
            "attempted_credential_sources": [],
        }
        issue = _load_mock_issue(args.mock_issue_json)
    else:
        try:
            settings = load_settings(args, issue_base_url=issue_ref.base_url)
        except ConfigurationError as exc:
            return _blocker("unsafe_or_invalid_config", str(exc), issue_ref=issue_ref), EXIT_BLOCKER
        settings_report = settings.redacted_report()
        missing = missing_live_requirements(settings)
        if missing:
            return (
                _blocker(
                    "missing_jira_api_or_credentials",
                    "Missing required Jira runtime settings: " + ", ".join(missing),
                    issue_ref=issue_ref,
                    settings_report=settings_report,
                ),
                EXIT_BLOCKER,
            )
        client = JiraClient(settings.base_url or issue_ref.base_url, settings.email or "", settings.token or "")
        try:
            issue = client.fetch_issue(issue_ref.key)
        except JiraApiError as exc:
            return (
                _blocker(
                    "jira_read_only_fetch_failed",
                    str(exc),
                    issue_ref=issue_ref,
                    settings_report=settings_report,
                ),
                EXIT_BLOCKER,
            )

    classification = classify_issue(issue)
    view = issue_to_view(issue)
    if not classification.accepted:
        return (
            _refusal(
                "non_requirement_issue",
                classification.blocker or "Issue is not a requirement/story/需求.",
                issue_ref=issue_ref,
                classification=classification.as_dict(),
                settings_report=settings_report,
            ),
            EXIT_BLOCKER,
        )

    test_cases = generate_test_cases(issue, classification)
    payload = build_comment_payload(
        issue_key=view.key or issue_ref.key,
        summary=view.summary,
        classification=classification,
        test_cases=test_cases,
    )

    if args.dry_run or args.mock_issue_json:
        preview_path = _write_preview(
            preview_dir=args.preview_dir,
            issue_key=view.key or issue_ref.key,
            issue_ref=issue_ref,
            settings_report=settings_report,
            classification=classification.as_dict(),
            test_cases=test_cases,
            comment_payload=payload,
        )
        return (
            {
                "status": "dry_run_preview_written",
                "issue": _issue_ref_dict(issue_ref),
                "classification": classification.as_dict(),
                "test_case_count": len(test_cases),
                "preview_path": str(preview_path),
                "jira_mutation": "skipped",
                "credential_report": settings_report,
            },
            EXIT_SUCCESS,
        )

    if settings is None:
        return _blocker("missing_jira_api_or_credentials", "Live Jira settings were not loaded."), EXIT_BLOCKER
    client = JiraClient(settings.base_url or issue_ref.base_url, settings.email or "", settings.token or "")
    try:
        comment_result = client.post_comment(view.key or issue_ref.key, payload)
    except JiraApiError as exc:
        return (
            _blocker(
                "jira_comment_post_failed",
                str(exc),
                issue_ref=issue_ref,
                settings_report=settings_report,
            ),
            EXIT_BLOCKER,
        )

    return (
        {
            "status": "jira_comment_posted",
            "issue": _issue_ref_dict(issue_ref),
            "classification": classification.as_dict(),
            "test_case_count": len(test_cases),
            "comment_id": comment_result.get("id"),
            "credential_report": settings_report,
        },
        EXIT_SUCCESS,
    )


def _load_mock_issue(path: str) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("mock issue JSON must contain an object")
    return data


def _write_preview(
    preview_dir: str,
    issue_key: str,
    issue_ref: IssueRef,
    settings_report: dict[str, Any],
    classification: dict[str, Any],
    test_cases: list[dict[str, Any]],
    comment_payload: dict[str, Any],
) -> Path:
    output_dir = Path(preview_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{issue_key}-test-cases-preview.json"
    preview = {
        "status": "dry_run_preview",
        "issue": _issue_ref_dict(issue_ref),
        "credential_report": settings_report,
        "classification": classification,
        "test_cases": test_cases,
        "comment_payload": comment_payload,
        "jira_mutation": "skipped",
    }
    output_path.write_text(json.dumps(preview, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path


def _blocker(
    code: str,
    message: str,
    issue_ref: IssueRef | None = None,
    settings_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": "blocker",
        "blocker": code,
        "message": message,
        "test_cases": [],
        "jira_mutation": "skipped",
    }
    if issue_ref:
        result["issue"] = _issue_ref_dict(issue_ref)
    if settings_report:
        result["credential_report"] = settings_report
    return result


def _refusal(
    code: str,
    message: str,
    issue_ref: IssueRef,
    classification: dict[str, Any],
    settings_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result = _blocker(code, message, issue_ref=issue_ref, settings_report=settings_report)
    result["status"] = "refusal"
    result["classification"] = classification
    return result


def _issue_ref_dict(issue_ref: IssueRef) -> dict[str, str]:
    return {
        "key": issue_ref.key,
        "base_url": issue_ref.base_url,
        "browse_url": issue_ref.browse_url,
    }


def _emit_json(result: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
    sys.stdout.write("\n")
