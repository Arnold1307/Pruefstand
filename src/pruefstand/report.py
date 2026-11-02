"""Validation for the prototype's deliberately small report contract."""

from __future__ import annotations

import re
from typing import Any

SEVERITIES = {"critical", "high", "medium", "low", "info"}
CATEGORIES = {"functional", "bug", "security", "tests", "architecture", "other"}
STATUSES = {"open", "accepted", "dismissed", "resolved"}
MAX_FINDINGS = 500
MAX_TEXT = 8_000
_SHA = re.compile(r"^[0-9a-f]{7,64}$", re.IGNORECASE)


class ReportError(ValueError):
    """Raised when a report violates the public JSON contract."""


def _text(value: Any, field: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ReportError(f"{field} must be a string")
    value = value.strip()
    if not value and not allow_empty:
        raise ReportError(f"{field} must not be empty")
    if len(value) > MAX_TEXT:
        raise ReportError(f"{field} exceeds {MAX_TEXT} characters")
    return value


def validate_report(value: Any) -> dict[str, Any]:
    """Validate and return a normalized report. Unknown fields are rejected."""
    if not isinstance(value, dict):
        raise ReportError("report must be a JSON object")
    allowed = {"schema_version", "project", "commit_sha", "rule_version", "findings"}
    extra = set(value) - allowed
    missing = allowed - set(value)
    if extra:
        raise ReportError(f"unknown report fields: {', '.join(sorted(extra))}")
    if missing:
        raise ReportError(f"missing report fields: {', '.join(sorted(missing))}")
    schema_version = value["schema_version"]
    if isinstance(schema_version, bool) or not isinstance(schema_version, (int, float)) or schema_version != 2:
        raise ReportError("schema_version must be integer 2")
    project = _text(value["project"], "project")
    commit = _text(value["commit_sha"], "commit_sha")
    if not _SHA.fullmatch(commit):
        raise ReportError("commit_sha must be a 7–64 character hexadecimal SHA")
    rule_version = _text(value["rule_version"], "rule_version")
    findings = value["findings"]
    if not isinstance(findings, list) or len(findings) > MAX_FINDINGS:
        raise ReportError(f"findings must be an array with at most {MAX_FINDINGS} entries")

    normalized = []
    seen = set()
    finding_fields = {
        "id", "rule_id", "file", "line", "category", "severity", "confidence", "title",
        "explanation", "evidence", "status",
    }
    for i, finding in enumerate(findings):
        prefix = f"findings[{i}]"
        if not isinstance(finding, dict):
            raise ReportError(f"{prefix} must be an object")
        extra = set(finding) - finding_fields
        missing = finding_fields - set(finding)
        if extra:
            raise ReportError(f"{prefix} has unknown fields: {', '.join(sorted(extra))}")
        if missing:
            raise ReportError(f"{prefix} is missing fields: {', '.join(sorted(missing))}")
        item = {key: _text(finding[key], f"{prefix}.{key}")
                for key in ("id", "rule_id", "file", "category", "severity", "title", "explanation", "status")}
        item["evidence"] = _text(finding["evidence"], f"{prefix}.evidence", allow_empty=True)
        if item["id"] in seen:
            raise ReportError(f"duplicate finding id: {item['id']}")
        seen.add(item["id"])
        if item["category"] not in CATEGORIES:
            raise ReportError(f"{prefix}.category is not supported")
        if item["severity"] not in SEVERITIES:
            raise ReportError(f"{prefix}.severity is not supported")
        if item["status"] not in STATUSES:
            raise ReportError(f"{prefix}.status is not supported")
        line = finding["line"]
        if line is not None and (not isinstance(line, int) or isinstance(line, bool) or line < 1):
            raise ReportError(f"{prefix}.line must be a positive integer or null")
        confidence = finding["confidence"]
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
            raise ReportError(f"{prefix}.confidence must be between 0 and 1")
        item["line"] = line
        item["confidence"] = float(confidence)
        normalized.append(item)

    return {
        "schema_version": 2,
        "project": project,
        "commit_sha": commit.lower(),
        "rule_version": rule_version,
        "findings": normalized,
    }
