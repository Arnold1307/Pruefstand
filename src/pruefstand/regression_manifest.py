"""Strict validation for versioned, adjudicated regression dataset manifests."""

from __future__ import annotations

import re
from typing import Any

from .report import CATEGORIES, SEVERITIES


_CASE_ID = re.compile(r"^CASE-[A-Za-z0-9-]{1,60}$")
_SPLITS = {"train", "validation", "test", "holdout"}
_ADJUDICATION = {"accepted", "provisional"}
_SOURCE_KINDS = {"public", "synthetic", "authorized-private"}


def _required_fields(value: dict[str, Any], expected: set[str], label: str) -> None:
    missing = expected - value.keys()
    extra = value.keys() - expected
    if missing:
        raise ValueError(f"{label} is missing fields: {', '.join(sorted(missing))}")
    if extra:
        raise ValueError(f"{label} has unknown fields: {', '.join(sorted(extra))}")


def _nonempty_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value.strip()


def validate_manifest(value: Any) -> dict[str, Any]:
    """Check every case and its provenance before a split can be scored or run."""
    if not isinstance(value, dict):
        raise ValueError("label manifest must be an object")
    _required_fields(value, {"schema_version", "dataset_version", "label_policy_version", "cases"}, "manifest")
    if type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise ValueError("label manifest schema_version must be integer 1")
    _nonempty_string(value["dataset_version"], "dataset_version")
    _nonempty_string(value["label_policy_version"], "label_policy_version")
    cases = value["cases"]
    if not isinstance(cases, list):
        raise ValueError("manifest cases must be an array")

    case_fields = {
        "case_id", "repository_id", "split", "language", "diff_file", "source",
        "expected_findings", "expected_no_findings", "abstention_reason", "reviewers", "adjudication",
    }
    source_fields = {"kind", "revision", "license", "transforms"}
    label_fields = {"file", "rule_id", "category", "severity", "line_range", "rationale"}
    seen: set[str] = set()
    repo_splits: dict[str, str] = {}
    for index, case in enumerate(cases):
        label = f"cases[{index}]"
        if not isinstance(case, dict):
            raise ValueError(f"{label} must be an object")
        _required_fields(case, case_fields, label)
        case_id = _nonempty_string(case["case_id"], f"{label}.case_id")
        if not _CASE_ID.fullmatch(case_id) or case_id in seen:
            raise ValueError(f"{label}.case_id has invalid or duplicate format")
        seen.add(case_id)
        repository = _nonempty_string(case["repository_id"], f"{label}.repository_id")
        split = case["split"]
        if not isinstance(split, str) or split not in _SPLITS:
            raise ValueError(f"{label}.split is not supported")
        if repository in repo_splits and repo_splits[repository] != split:
            raise ValueError(f"repository {repository} leaks across dataset splits")
        repo_splits[repository] = split
        _nonempty_string(case["language"], f"{label}.language")
        _nonempty_string(case["diff_file"], f"{label}.diff_file")

        source = case["source"]
        if not isinstance(source, dict):
            raise ValueError(f"{label}.source must be an object")
        _required_fields(source, source_fields, f"{label}.source")
        if not isinstance(source["kind"], str) or source["kind"] not in _SOURCE_KINDS:
            raise ValueError(f"{label}.source.kind is not supported")
        for field in ("revision", "license"):
            _nonempty_string(source[field], f"{label}.source.{field}")
        if not isinstance(source["transforms"], list) or any(not isinstance(x, str) for x in source["transforms"]):
            raise ValueError(f"{label}.source.transforms must be an array of strings")

        if not isinstance(case["adjudication"], str) or case["adjudication"] not in _ADJUDICATION:
            raise ValueError(f"{label}.adjudication is not supported")
        reviewers = case["reviewers"]
        if (not isinstance(reviewers, list) or len(reviewers) < 2
                or any(not isinstance(x, str) or not x.strip() for x in reviewers)
                or len(set(reviewers)) != len(reviewers)):
            raise ValueError(f"{label}.reviewers must contain at least two distinct reviewer IDs")
        abstention = case["abstention_reason"]
        if abstention is not None and (not isinstance(abstention, str) or not abstention.strip()):
            raise ValueError(f"{label}.abstention_reason must be null or a non-empty string")

        expected = case["expected_findings"]
        if not isinstance(expected, list) or not isinstance(case["expected_no_findings"], bool):
            raise ValueError(f"{label} has invalid expected labels")
        if case["expected_no_findings"] != (len(expected) == 0):
            raise ValueError(f"{label}.expected_no_findings disagrees with expected_findings")
        for finding_index, finding in enumerate(expected):
            finding_label = f"{label}.expected_findings[{finding_index}]"
            if not isinstance(finding, dict):
                raise ValueError(f"{finding_label} must be an object")
            _required_fields(finding, label_fields, finding_label)
            _nonempty_string(finding["file"], f"{finding_label}.file")
            _nonempty_string(finding["rule_id"], f"{finding_label}.rule_id")
            _nonempty_string(finding["rationale"], f"{finding_label}.rationale")
            if (not isinstance(finding["category"], str) or finding["category"] not in CATEGORIES
                    or not isinstance(finding["severity"], str) or finding["severity"] not in SEVERITIES):
                raise ValueError(f"{finding_label} has an unsupported category or severity")
            line_range = finding["line_range"]
            if (not isinstance(line_range, list) or len(line_range) != 2
                    or any(type(line) is not int or line < 1 for line in line_range)
                    or line_range[1] < line_range[0]):
                raise ValueError(f"{finding_label}.line_range must be an ordered positive line range")
    return value
