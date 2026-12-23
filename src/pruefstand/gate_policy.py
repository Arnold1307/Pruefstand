"""Evidence-based pipeline quality gate policy evaluator.

Standard behavior:
Only findings with category == "security", severity in {"critical", "high"},
and verified evidence will cause the gate to fail (pass=False).
All other findings remain informative only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class GateResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)
    blocked_findings: list[dict[str, Any]] = field(default_factory=list)


def evaluate_gate(
    findings: list[dict[str, Any]],
    policy: dict[str, Any] | None = None,
) -> GateResult:
    """Evaluate a collection of findings against the quality gate policy.

    Standard policy:
        - Block only when category is 'security'
        - Block only when severity is 'critical' or 'high'
        - Require non-empty verified evidence before blocking
        - Support allowlists and custom configuration overrides
    """
    effective_policy = policy or {}
    unknown = set(effective_policy) - {"block_categories", "block_severities", "allow_rules", "require_evidence"}
    if unknown:
        raise ValueError(f"unknown gate policy keys: {', '.join(sorted(unknown))}")

    raw_categories = effective_policy.get("block_categories", ["security"])
    block_categories = {c.lower() for c in raw_categories}

    raw_severities = effective_policy.get("block_severities", ["critical", "high"])
    block_severities = {s.lower() for s in raw_severities}

    allow_rules = set(effective_policy.get("allow_rules", []))
    require_evidence = bool(effective_policy.get("require_evidence", True))

    reasons: list[str] = []
    blocked: list[dict[str, Any]] = []

    for finding in findings:
        rule_id = str(finding.get("rule_id") or finding.get("id") or "unknown")
        if rule_id in allow_rules:
            continue

        category = str(finding.get("category", "")).lower()
        severity = str(finding.get("severity", "")).lower()

        if category not in block_categories:
            continue

        if severity not in block_severities:
            continue

        evidence = finding.get("evidence")
        has_evidence = False
        if isinstance(evidence, str) and evidence.strip():
            has_evidence = True
        elif isinstance(evidence, (dict, list)) and evidence:
            has_evidence = True

        if require_evidence and not has_evidence:
            continue

        file_path = finding.get("file", "unknown")
        line = finding.get("line")
        line_str = f":{line}" if line is not None else ""
        reason = f"Blocking {category.upper()} finding [{rule_id}] in {file_path}{line_str} with verified evidence"
        reasons.append(reason)
        blocked.append(finding)

    passed = len(blocked) == 0
    return GateResult(passed=passed, reasons=reasons, blocked_findings=blocked)
