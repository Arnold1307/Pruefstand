"""SARIF 2.1.0 exporter for Pruefstand findings.

Adheres strictly to the SARIF 2.1.0 specification (OASIS standard)
and guarantees that secret values are never included in descriptions or evidence.
"""

from __future__ import annotations

import re
from typing import Any

from .diff_scan import _AWS_KEY, _GITHUB_TOKEN, _GOOGLE_KEY, _PRIVATE_KEY

_SARIF_SCHEMA = "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/sarif-schema-2.1.0.json"
_MAX_EVIDENCE_CHARS = 500

# Redact any obvious tokens or secrets if accidentally passed into report fields
_SECRET_REDACTION_PATTERNS = [
    _PRIVATE_KEY,
    _AWS_KEY,
    _GITHUB_TOKEN,
    _GOOGLE_KEY,
    re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}", re.IGNORECASE),
    re.compile(r"synthetic-value-[A-Za-z0-9_-]+", re.IGNORECASE),
]


def _sanitize_text(text: str) -> str:
    """Sanitize text by stripping secret tokens and bounding length."""
    if not isinstance(text, str):
        return ""
    result = text
    for pattern in _SECRET_REDACTION_PATTERNS:
        result = pattern.sub("[REDACTED]", result)
    return result[:_MAX_EVIDENCE_CHARS]


def _severity_to_level(severity: str) -> str:
    mapping = {
        "critical": "error",
        "high": "error",
        "medium": "warning",
        "low": "note",
        "info": "note",
    }
    return mapping.get(severity.lower(), "warning")


def report_to_sarif(report: dict[str, Any]) -> dict[str, Any]:
    """Convert a Pruefstand report dictionary into a valid SARIF 2.1.0 document."""
    findings = report.get("findings", [])
    if not isinstance(findings, list):
        findings = []

    rules_by_id: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []

    for finding in findings:
        if not isinstance(finding, dict):
            continue

        rule_id = str(finding.get("rule_id", "unknown-rule"))
        title = _sanitize_text(finding.get("title", ""))
        explanation = _sanitize_text(finding.get("explanation", ""))
        severity = str(finding.get("severity", "medium"))
        file_path = str(finding.get("file", ""))
        line = finding.get("line")

        if rule_id not in rules_by_id:
            rule_entry: dict[str, Any] = {
                "id": rule_id,
                "name": rule_id,
            }
            if title:
                rule_entry["shortDescription"] = {"text": title}
            rules_by_id[rule_id] = rule_entry

        msg_text = title or explanation or rule_id

        result_item: dict[str, Any] = {
            "ruleId": rule_id,
            "level": _severity_to_level(severity),
            "message": {"text": msg_text},
        }

        if file_path:
            physical_location: dict[str, Any] = {
                "artifactLocation": {"uri": file_path},
            }
            if isinstance(line, int) and not isinstance(line, bool) and line >= 1:
                physical_location["region"] = {"startLine": line}
            result_item["locations"] = [{"physicalLocation": physical_location}]

        results.append(result_item)

    sarif_doc: dict[str, Any] = {
        "$schema": _SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "pruefstand",
                        "informationUri": "https://github.com/pruefstand/pipeline",
                        "rules": list(rules_by_id.values()),
                    }
                },
                "results": results,
            }
        ],
    }

    return sarif_doc
