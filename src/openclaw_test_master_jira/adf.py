from __future__ import annotations

from typing import Any

from .classifier import Classification


def build_comment_payload(
    issue_key: str, summary: str, classification: Classification, test_cases: list[dict[str, Any]]
) -> dict[str, Any]:
    lines: list[str] = [
        f"OpenClaw Test Master generated {len(test_cases)} structured test case(s) for {issue_key}.",
        f"Source summary: {summary}",
        "Classification: accepted as requirement/story/需求.",
        "Classification reasons: " + "; ".join(classification.reasons),
        "",
    ]
    for case in test_cases:
        lines.extend(_case_lines(case))
        lines.append("")
    return {
        "body": {
            "type": "doc",
            "version": 1,
            "content": [_paragraph(line) for line in lines],
        }
    }


def _case_lines(case: dict[str, Any]) -> list[str]:
    lines = [
        f"{case['id']} - {case['title']}",
        f"Category: {case['category']} | Priority: {case['priority']}",
        "Preconditions:",
    ]
    lines.extend(f"- {item}" for item in case.get("preconditions", []))
    lines.append("Steps:")
    for step in case.get("steps", []):
        lines.append(f"{step.get('step')}. {step.get('action')}")
    lines.append("Expected result:")
    lines.append(str(case.get("expected_result") or ""))
    trace = case.get("traceability", {})
    lines.append(
        "Trace: "
        + str(trace.get("jira_issue", ""))
        + " | "
        + str(trace.get("source_text", ""))[:240]
    )
    review_notes = case.get("review_notes") or []
    if review_notes:
        lines.append("Review notes:")
        lines.extend(f"- {note}" for note in review_notes)
    return lines


def _paragraph(text: str) -> dict[str, Any]:
    if not text:
        return {"type": "paragraph"}
    return {"type": "paragraph", "content": [{"type": "text", "text": text}]}
