from __future__ import annotations

import re
from typing import Any

from .classifier import Classification, IssueView, issue_to_view


AC_HEADING_RE = re.compile(r"^(acceptance criteria|ac|验收|验收标准|done_when)\s*:?\s*$", re.I)
BULLET_RE = re.compile(r"^\s*(?:[-*]|\d+[.)]|[（(]?\d+[）)]|[一二三四五六七八九十]+[、.])\s*(.+?)\s*$")
REQUIREMENT_LINE_RE = re.compile(
    r"\b(should|must|shall|can|allow|support|validate|display|return|save|create)\b|应该|必须|可以|能够|支持|校验|展示|返回|保存|创建",
    re.I,
)


def generate_test_cases(
    issue: dict[str, Any], classification: Classification, max_cases: int = 8
) -> list[dict[str, Any]]:
    if not classification.accepted:
        return []
    view = issue_to_view(issue)
    criteria = extract_acceptance_criteria(view)
    if not criteria:
        criteria = _fallback_source_points(view)

    cases: list[dict[str, Any]] = []
    for index, criterion in enumerate(criteria[:max_cases], start=1):
        cases.append(_case_from_criterion(view, classification, criterion, index))
    return cases


def extract_acceptance_criteria(view: IssueView) -> list[str]:
    text = "\n".join([view.summary, view.description])
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    criteria: list[str] = []
    in_ac_section = False

    for line in lines:
        if AC_HEADING_RE.search(line):
            in_ac_section = True
            continue
        bullet = BULLET_RE.match(line)
        if in_ac_section and bullet:
            criteria.append(_clean_source_text(bullet.group(1)))
            continue
        if in_ac_section and not bullet and len(line) < 80 and line.endswith(":"):
            break
        if REQUIREMENT_LINE_RE.search(line):
            criteria.append(_clean_source_text(bullet.group(1) if bullet else line))

    return _dedupe_nonempty(criteria)


def _fallback_source_points(view: IssueView) -> list[str]:
    points: list[str] = []
    if view.summary:
        points.append(view.summary)
    paragraphs = [
        line.strip()
        for line in view.description.splitlines()
        if line.strip() and not AC_HEADING_RE.search(line)
    ]
    points.extend(paragraphs[:3])
    return _dedupe_nonempty(points)


def _case_from_criterion(
    view: IssueView, classification: Classification, criterion: str, index: int
) -> dict[str, Any]:
    case_id = f"TC-{view.key}-{index:03d}" if view.key else f"TC-JIRA-{index:03d}"
    sparse_detail = len(criterion.split()) < 8 and len(view.description.split()) < 20
    return {
        "id": case_id,
        "title": _title_from_criterion(criterion),
        "category": "functional",
        "priority": "P1" if index == 1 else "P2",
        "preconditions": [
            "The implementation under test is available in a test environment.",
            f"Jira issue {view.key or '<unknown>'} is the source requirement.",
        ],
        "steps": [
            {
                "step": 1,
                "action": "Prepare the user role, data, and system state required by the source requirement.",
            },
            {
                "step": 2,
                "action": f"Exercise the behavior described by the source text: {criterion}",
            },
            {
                "step": 3,
                "action": "Capture the visible result, returned data, or persisted state.",
            },
        ],
        "expected_result": criterion,
        "traceability": {
            "jira_issue": view.key,
            "classification_category": classification.category,
            "source_text": criterion[:500],
        },
        "review_notes": [
            "Requirement detail is sparse; add concrete data, UI, and role specifics before manual execution."
        ]
        if sparse_detail
        else [],
    }


def _title_from_criterion(criterion: str) -> str:
    cleaned = _clean_source_text(criterion)
    if len(cleaned) <= 96:
        return f"Verify {cleaned}"
    return f"Verify {cleaned[:93].rstrip()}..."


def _clean_source_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip(" -\t")


def _dedupe_nonempty(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = _clean_source_text(value)
        key = cleaned.lower()
        if not cleaned or key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result
