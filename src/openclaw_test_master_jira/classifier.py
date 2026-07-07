from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


ACCEPTED_TYPE_NAMES = {
    "story",
    "user story",
    "requirement",
    "requirements",
    "需求",
    "用户故事",
}

ACCEPTED_LABELS = {
    "story",
    "user-story",
    "user_story",
    "requirement",
    "requirements",
    "req",
    "需求",
}

TEXT_MARKERS = [
    re.compile(r"\bas a\b.+\bi want\b", re.I | re.S),
    re.compile(r"\bacceptance criteria\b", re.I),
    re.compile(r"\brequirement\b", re.I),
    re.compile(r"\buser story\b", re.I),
    re.compile(r"用户故事"),
    re.compile(r"需求"),
    re.compile(r"验收"),
]


@dataclass(frozen=True)
class IssueView:
    key: str
    summary: str
    description: str
    issue_type: str
    labels: list[str]


@dataclass(frozen=True)
class Classification:
    accepted: bool
    category: str
    confidence: float
    reasons: list[str]
    blocker: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "category": self.category,
            "confidence": self.confidence,
            "reasons": self.reasons,
            "blocker": self.blocker,
        }


def issue_to_view(issue: dict[str, Any]) -> IssueView:
    fields = issue.get("fields") if isinstance(issue.get("fields"), dict) else {}
    issue_type_obj = fields.get("issuetype") if isinstance(fields.get("issuetype"), dict) else {}
    labels = fields.get("labels") if isinstance(fields.get("labels"), list) else []
    return IssueView(
        key=str(issue.get("key") or ""),
        summary=str(fields.get("summary") or ""),
        description=adf_to_text(fields.get("description") or ""),
        issue_type=str(issue_type_obj.get("name") or ""),
        labels=[str(label) for label in labels],
    )


def classify_issue(issue: dict[str, Any]) -> Classification:
    view = issue_to_view(issue)
    reasons: list[str] = []
    category = "unknown"

    normalized_type = _normalize(view.issue_type)
    if normalized_type in ACCEPTED_TYPE_NAMES:
        category = "requirement_story"
        reasons.append(f"issue_type:{view.issue_type}")

    normalized_labels = {_normalize(label) for label in view.labels}
    matching_labels = sorted(normalized_labels.intersection(ACCEPTED_LABELS))
    if matching_labels:
        category = "requirement_story"
        reasons.append("labels:" + ",".join(matching_labels))

    searchable_text = "\n".join([view.summary, view.description]).strip()
    marker_hits = [pattern.pattern for pattern in TEXT_MARKERS if pattern.search(searchable_text)]
    if marker_hits:
        category = "requirement_story"
        reasons.append("text_markers:" + ",".join(marker_hits[:3]))

    if not reasons:
        return Classification(
            accepted=False,
            category="non_requirement",
            confidence=0.0,
            reasons=[],
            blocker=(
                "Issue is not classifiable as requirement/story/需求 from type, "
                "labels, summary, or description."
            ),
        )

    confidence = min(0.95, 0.55 + 0.15 * len(reasons))
    return Classification(
        accepted=True,
        category=category,
        confidence=confidence,
        reasons=reasons,
    )


def adf_to_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(part for part in (adf_to_text(item) for item in value) if part)
    if not isinstance(value, dict):
        return ""
    if value.get("type") == "text":
        return str(value.get("text") or "")
    parts = [adf_to_text(child) for child in value.get("content", [])]
    separator = "\n" if value.get("type") in {"doc", "bulletList", "orderedList"} else " "
    return separator.join(part.strip() for part in parts if part and part.strip()).strip()


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())
