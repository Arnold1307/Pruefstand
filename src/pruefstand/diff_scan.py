"""Small deterministic scanner for added lines in a unified diff.

This is a prototype, not a replacement for Gitleaks or a full SAST scanner.
Matched secret material is never copied into finding text or evidence.
"""

from __future__ import annotations

import hashlib
import io
import re
from typing import Any

from .report import MAX_FINDINGS, validate_report

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_AWS_KEY = re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")
_GITHUB_TOKEN = re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,255}\b")
_GOOGLE_KEY = re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")
_PRIVATE_KEY = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")
_ASSIGNMENT = re.compile(
    r"(?i)\b([A-Za-z0-9_-]*(?:password|passwd|secret|token|api[_-]?key|access[_-]?token|client[_-]?secret))\b"
    r"\s*[:=]\s*(?:(['\"])([^'\"\r\n]{8,})\2|([A-Za-z0-9_./+=-]{12,}))"
)
_PLACEHOLDER = re.compile(
    r"(?i)^(?:"
    r"your(?:[_-][a-z0-9]+){1,5}|replace[_-]?me|change[_-]?me|set[_-]?me|"
    r"example|placeholder|redacted|dummy|xxx+|test(?:[_-]?only)?"
    r")$"
)
MAX_DIFF_LINES = 250_000


def _finding_id(path: str, line: int, rule: str) -> str:
    digest = hashlib.sha256(f"{path}:{line}:{rule}".encode("utf-8")).hexdigest()[:12]
    return f"PS-SECRET-{digest}"


def scan_unified_diff(diff: str, *, project: str, commit_sha: str, rule_version: str) -> dict[str, Any]:
    """Inspect added lines only and return a validated schema-v2 report."""
    if not isinstance(diff, str):
        raise TypeError("diff must be text")
    if len(diff) > 5_000_000:
        raise ValueError("diff exceeds 5 MB")

    findings = []
    path = None
    new_line = None
    in_hunk = False
    for line_index, raw in enumerate(io.StringIO(diff), start=1):
        if line_index > MAX_DIFF_LINES:
            raise ValueError(f"diff exceeds {MAX_DIFF_LINES} lines")
        if raw.startswith("diff --git "):
            path, new_line = None, None
            in_hunk = False
            continue
        hunk = _HUNK.match(raw)
        if hunk:
            new_line = int(hunk.group(1))
            in_hunk = True
            continue
        if not in_hunk and raw.startswith("+++ b/"):
            path = raw[6:].rstrip("\r\n")
            continue
        if not in_hunk and raw.startswith("+++ "):
            path = raw[4:].strip()
            continue
        if not in_hunk:
            continue
        if raw.startswith("\\ No newline at end of file"):
            continue
        if not raw:
            continue
        marker = raw[0]
        if marker == "+" and not raw.startswith("+++"):
            if path is not None and new_line is not None:
                code = raw[1:]
                new_findings = _scan_line(path, new_line, code)
                if len(findings) + len(new_findings) > MAX_FINDINGS:
                    raise ValueError(f"diff produces more than {MAX_FINDINGS} findings; scan aborted")
                findings.extend(new_findings)
            if new_line is not None:
                new_line += 1
        elif marker == " ":
            if new_line is not None:
                new_line += 1
        # Removed lines do not advance the new-file line number.

    report = {
        "schema_version": 2,
        "project": project,
        "commit_sha": commit_sha,
        "rule_version": rule_version,
        "findings": findings,
    }
    return validate_report(report)


def _scan_line(path: str, line: int, code: str) -> list[dict[str, Any]]:
    matches: list[tuple[str, str, float]] = []
    if _PRIVATE_KEY.search(code):
        matches.append(("private-key", "Private key material added", 1.0))
    if _AWS_KEY.search(code):
        matches.append(("aws-access-key", "AWS access key identifier added", 0.95))
    if _GITHUB_TOKEN.search(code):
        matches.append(("github-token", "GitHub token added", 0.99))
    if _GOOGLE_KEY.search(code):
        matches.append(("google-api-key", "Google API key added", 0.98))
    assignment = _ASSIGNMENT.search(code)
    assigned_value = (assignment.group(3) or assignment.group(4)) if assignment else None
    if not matches and assignment and assigned_value and not _PLACEHOLDER.fullmatch(assigned_value):
        matches.append(("credential-assignment", f"Possible hard-coded {assignment.group(1)} added", 0.78))

    findings = []
    for rule, title, confidence in matches:
        findings.append({
            "id": _finding_id(path, line, rule),
            "rule_id": rule,
            "file": path or "unknown",
            "line": line,
            "category": "security",
            "severity": "high" if confidence >= 0.95 else "medium",
            "confidence": confidence,
            "title": title,
            "explanation": "Eine neue Diff-Zeile passt auf eine lokale Secret-Erkennungsregel. Prüfe, ob ein echter Zugangswert eingecheckt wurde; bereinige gegebenenfalls auch die Git-Historie und rotiere das Geheimnis.",
            "evidence": f"Deterministische Regel {rule} hat in {path}:{line} ausgelöst. Der mögliche Geheimniswert wurde nicht gespeichert.",
            "status": "open",
        })
    return findings


def contains_secret_indicators(text: str) -> bool:
    """Conservatively check all diff/context lines before any external transfer.

    Unlike the report scanner, this guard includes added, removed, and context
    lines. It returns only a boolean and never includes matched material.
    """
    if not isinstance(text, str):
        raise TypeError("text must be text")
    for index, raw in enumerate(io.StringIO(text), start=1):
        line = raw
        if raw.startswith(("+", "-", " ")) and not raw.startswith(("+++", "---")):
            line = raw[1:]
        if _scan_line("guard", index, line):
            return True
    return False
