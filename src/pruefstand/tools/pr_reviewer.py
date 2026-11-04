"""``review`` – structured MR review (cf. PR-Agent's PRReviewer)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from ..integrations import IntegrationError
from ..markdown import render_review
from ..pr_processing import added_locations, estimate_effort
from ..report import CATEGORIES, SEVERITIES, validate_report
from .base import BaseTool, InvalidModelItem, ToolResult, safe_text

_TEST_PATH = re.compile(r"(^|/)(tests?|spec|__tests__)(/|$)|(^|/)test_[^/]+$|_test\.[a-z]+$|Test\.[a-zA-Z]+$|\.spec\.[a-z]+$")
_RULE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")


def _finding_id(file: str, line: int, rule: str, title: str) -> str:
    digest = hashlib.sha256(f"{file}:{line}:{rule}:{title}".encode("utf-8")).hexdigest()[:12]
    return f"PS-AI-{digest}"


class PRReviewer(BaseTool):
    name = "review"
    section = "pr_reviewer"

    def _heuristic_review(self) -> dict[str, Any]:
        cfg = self.settings.section(self.section)
        has_tests = any(_TEST_PATH.search(p.path) for p in self.patches if p.added)
        secrets = len(self.scan["findings"])
        return {
            "estimated_effort": estimate_effort(self.patches) if cfg["require_estimate_effort"] else None,
            "effort_source": "Heuristik nach Diffgröße",
            "summary": "",
            "relevant_tests": ("ja (Testdateien geändert)" if has_tests else "nein (keine Testdateien im Diff)")
            if cfg["require_tests_review"] else None,
            "security_concerns": (f"{secrets} mögliche(s) Secret(s) in hinzugefügten Zeilen" if secrets else
                                  "Keine lokalen Secret-Funde (Heuristik ohne Vollständigkeitsgarantie)")
            if cfg["require_security_review"] else None,
        }

    def _model_findings(self, raw: dict[str, Any], review: dict[str, Any]) -> list[dict[str, Any]]:
        cfg = self.settings.section(self.section)
        effort = raw.get("estimated_effort")
        if cfg["require_estimate_effort"] and isinstance(effort, int) and not isinstance(effort, bool) and 1 <= effort <= 5:
            review["estimated_effort"], review["effort_source"] = effort, "Modell"
        for key, limit in (("summary", 2_000), ("relevant_tests", 300), ("security_concerns", 2_000)):
            if review.get(key) is None and key != "summary":
                continue
            try:
                value = safe_text(raw.get(key), key, limit)
            except InvalidModelItem:
                continue
            if key == "security_concerns" and self.scan["findings"]:
                continue  # local secret result stays authoritative
            review[key] = value if key == "summary" else f"{value} (Modell)"
        issues = raw.get("key_issues", [])
        if not isinstance(issues, list):
            raise IntegrationError("model review has an invalid key_issues list")
        added = added_locations(self.mr.diff)
        findings, dropped = [], 0
        for issue in issues[:cfg["num_max_findings"]]:
            try:
                if not isinstance(issue, dict):
                    raise InvalidModelItem("issue must be an object")
                file = safe_text(issue.get("file"), "file", 1_000)
                line = issue.get("line")
                if not isinstance(line, int) or isinstance(line, bool) or (file, line) not in added:
                    raise InvalidModelItem("finding must cite an added line")
                rule_id = safe_text(issue.get("rule_id"), "rule_id", 80).lower()
                if not _RULE_ID.fullmatch(rule_id):
                    rule_id = "model-unclassified"
                category, severity = issue.get("category"), issue.get("severity")
                if category not in CATEGORIES or severity not in SEVERITIES:
                    raise InvalidModelItem("unsupported category or severity")
                confidence = issue.get("confidence")
                if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
                    raise InvalidModelItem("invalid confidence")
                evidence = safe_text(issue.get("evidence"), "evidence", 2_000)
                title = safe_text(issue.get("title"), "title", 300)
                findings.append({
                    "id": _finding_id(file, line, rule_id, title), "rule_id": rule_id, "file": file,
                    "line": line, "category": category, "severity": severity,
                    "confidence": float(confidence), "title": title,
                    "explanation": safe_text(issue.get("explanation"), "explanation", 4_000),
                    "evidence": evidence, "status": "open",
                })
            except InvalidModelItem:
                dropped += 1
        if dropped:
            self.notes.append(f"{dropped} Modellbefund(e) verworfen (ungültig, ohne Beleg auf einer "
                              "hinzugefügten Zeile oder mit möglichem Secret).")
        return findings

    def run(self) -> ToolResult:
        review = self._heuristic_review()
        findings = list(self.scan["findings"])
        model_used = False
        if self.model_ready():
            cfg = self.settings.section(self.section)
            raw = self.ask_model(
                num_max_findings=cfg["num_max_findings"],
                style_rule="" if cfg["include_style_findings"] else
                "Melde keine reinen Stil-, Format- oder Namensbefunde.")
            seen = {f["id"] for f in findings}
            findings += [f for f in self._model_findings(raw, review) if f["id"] not in seen]
            model_used = True
        report = validate_report({
            "schema_version": 2, "project": self.mr.project, "commit_sha": self.mr.commit_sha,
            "rule_version": self.settings.get("config", "rule_version"), "findings": findings})
        review["model_used"] = model_used
        markdown = render_review(report, review, self.notes, model_used)
        return ToolResult(self.name, {"report": report, "review": review}, markdown, model_used, self.notes)
