"""Validation for the versioned, human-authored review feedback artifact."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any


DECISIONS = {"helpful", "false_positive", "unclear"}
_SHA = re.compile(r"^[0-9a-f]{7,64}$", re.IGNORECASE)
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")


class FeedbackError(ValueError):
    """Raised when a feedback artifact does not satisfy its public contract."""


def _fields(value: dict[str, Any], expected: set[str], label: str) -> None:
    extra = set(value) - expected
    missing = expected - set(value)
    if extra:
        raise FeedbackError(f"{label} has unknown fields: {', '.join(sorted(extra))}")
    if missing:
        raise FeedbackError(f"{label} is missing fields: {', '.join(sorted(missing))}")


def _text(value: Any, field: str, *, allow_empty: bool = False, limit: int = 8_000) -> str:
    if not isinstance(value, str):
        raise FeedbackError(f"{field} must be a string")
    normalized = value.strip()
    if not normalized and not allow_empty:
        raise FeedbackError(f"{field} must not be empty")
    if len(normalized) > limit:
        raise FeedbackError(f"{field} exceeds {limit} characters")
    return normalized


def validate_feedback(value: Any) -> dict[str, Any]:
    """Validate and normalize one local feedback export."""
    if not isinstance(value, dict):
        raise FeedbackError("feedback must be a JSON object")
    _fields(value, {"feedback_version", "source", "created_at", "reviews"}, "feedback")
    version = value["feedback_version"]
    if isinstance(version, bool) or version != 1 or not isinstance(version, int):
        raise FeedbackError("feedback_version must be integer 1")

    source = value["source"]
    if not isinstance(source, dict):
        raise FeedbackError("source must be an object")
    _fields(source, {"project", "commit_sha"}, "source")
    project = _text(source["project"], "source.project")
    commit_sha = _text(source["commit_sha"], "source.commit_sha")
    if not _SHA.fullmatch(commit_sha):
        raise FeedbackError("source.commit_sha must be a 7-64 character hexadecimal SHA")

    created_at = _text(value["created_at"], "created_at")
    if not _TIMESTAMP.fullmatch(created_at):
        raise FeedbackError("created_at must be an ISO 8601 timestamp with a timezone")
    try:
        datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise FeedbackError("created_at is not a valid timestamp") from exc

    reviews = value["reviews"]
    if not isinstance(reviews, list) or not reviews:
        raise FeedbackError("reviews must be a non-empty array")
    normalized_reviews = []
    seen: set[str] = set()
    for index, review in enumerate(reviews):
        label = f"reviews[{index}]"
        if not isinstance(review, dict):
            raise FeedbackError(f"{label} must be an object")
        _fields(review, {"finding_id", "decision", "rationale"}, label)
        finding_id = _text(review["finding_id"], f"{label}.finding_id")
        if finding_id in seen:
            raise FeedbackError(f"duplicate finding_id: {finding_id}")
        seen.add(finding_id)
        decision = _text(review["decision"], f"{label}.decision")
        if decision not in DECISIONS:
            raise FeedbackError(f"{label}.decision is not supported")
        rationale = _text(review["rationale"], f"{label}.rationale", allow_empty=True, limit=2_000)
        if decision in {"false_positive", "unclear"} and not rationale:
            raise FeedbackError(f"{label}.rationale is required for this decision")
        normalized_reviews.append({"finding_id": finding_id, "decision": decision, "rationale": rationale})

    return {
        "feedback_version": 1,
        "source": {"project": project, "commit_sha": commit_sha.lower()},
        "created_at": created_at,
        "reviews": normalized_reviews,
    }
