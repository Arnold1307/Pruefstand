"""``review`` – structured MR review (cf. PR-Agent's PRReviewer)."""

from __future__ import annotations

import re
from typing import Any

from ..integrations import IntegrationError
from ..markdown import render_review
from ..pr_processing import added_locations, estimate_effort
from ..report import CATEGORIES, SEVERITIES, validate_report
from .base import RULE_ID, BaseTool, InvalidModelItem, ToolResult, is_int, safe_text, stable_id

_TEST_PATH = re.compile(r"(^|/)(tests?|spec|__tests__)(/|$)|(^|/)test_[^/]+$|_test\.[a-z]+$|Test\.[a-zA-Z]+$|\.spec\.[a-z]+$")
_ASSESSMENT_FIELDS = (("summary", 2_000), ("relevant_tests", 300), ("security_concerns", 2_000))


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

    def _apply_model_assessment(self, raw: dict[str, Any], review: dict[str, Any]) -> None:
        """Take over effort and assessment texts the model provides, where enabled and valid."""
        effort = raw.get("estimated_effort")
        if review["estimated_effort"] is not None and is_int(effort) and 1 <= effort <= 5:
            review["estimated_effort"], review["effort_source"] = effort, "Modell"
        for key, limit in _ASSESSMENT_FIELDS:
            disabled = key != "summary" and review.get(key) is None
            local_secret_result = key == "security_concerns" and self.scan["findings"]
            if disabled or local_secret_result:  # the local secret result stays authoritative
                continue
            try:
                value = safe_text(raw.get(key), key, limit)
            except InvalidModelItem:
                continue
            review[key] = value if key == "summary" else f"{value} (Modell)"

    def _validate_issue(self, issue: Any, added: set[tuple[str, int]]) -> dict[str, Any]:
        """Turn one model issue into a schema-v2 finding or raise InvalidModelItem."""
        if not isinstance(issue, dict):
            raise InvalidModelItem("issue must be an object")
        file = safe_text(issue.get("file"), "file", 1_000)
        line = issue.get("line")
        if not is_int(line) or (file, line) not in added:
            raise InvalidModelItem("finding must cite an added line")
        rule_id = safe_text(issue.get("rule_id"), "rule_id", 80).lower()
        if not RULE_ID.fullmatch(rule_id):
            rule_id = "model-unclassified"
        category, severity = issue.get("category"), issue.get("severity")
        if category not in CATEGORIES or severity not in SEVERITIES:
            raise InvalidModelItem("unsupported category or severity")
        confidence = issue.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
            raise InvalidModelItem("invalid confidence")
        title = safe_text(issue.get("title"), "title", 300)
        return {"id": stable_id("PS-AI", file, line, rule_id, title), "rule_id": rule_id, "file": file,
                "line": line, "category": category, "severity": severity, "confidence": float(confidence),
                "title": title, "explanation": safe_text(issue.get("explanation"), "explanation", 4_000),
                "evidence": safe_text(issue.get("evidence"), "evidence", 2_000), "status": "open"}

    def _model_findings(self, raw: dict[str, Any]) -> list[dict[str, Any]]:
        issues = raw.get("key_issues", [])
        if not isinstance(issues, list):
            raise IntegrationError("model review has an invalid key_issues list")
        added = added_locations(self.mr.diff)
        findings, dropped = [], 0
        for issue in issues[:self.settings.get(self.section, "num_max_findings")]:
            try:
                findings.append(self._validate_issue(issue, added))
            except InvalidModelItem:
                dropped += 1
        if dropped:
            self.notes.append(f"{dropped} Modellbefund(e) verworfen (ungültig, ohne Beleg auf einer "
                              "hinzugefügten Zeile oder mit möglichem Secret).")
        return findings

    def _spec_notes(self, model_used: bool) -> None:
        """Say in the report which acceptance criteria were checked and which were not."""
        spec = self.options.get("spec")
        if spec is None:
            self.notes.append("Spec-Kontext fehlt: Akzeptanzkriterien nicht geprüft; "
                              "nur deterministische und heuristische Prüfungen.")
        elif not model_used:
            self.notes.append(f"Spec {spec.ticket_id} vorhanden, aber nicht geprüft: Modell nicht aktiv "
                              f"({len(spec.criteria)} Akzeptanzkriterien ungeprüft).")
        else:
            self.notes.append(f"Spec {spec.ticket_id}: {len(spec.criteria)} Akzeptanzkriterien im Prüfkontext "
                              "übergeben (Bewertung durch das Modell, nicht vollständig belegt).")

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
            self._apply_model_assessment(raw, review)
            seen = {f["id"] for f in findings}
            for finding in self._model_findings(raw):
                if finding["id"] not in seen:  # the model may repeat an issue verbatim
                    seen.add(finding["id"])
                    findings.append(finding)
            model_used = True
        self._spec_notes(model_used)
        report = validate_report({
            "schema_version": 2, "project": self.mr.project, "commit_sha": self.mr.commit_sha,
            "rule_version": self.settings.get("config", "rule_version"), "findings": findings})
        review["model_used"] = model_used
        markdown = render_review(report, review, self.notes, model_used)
        return ToolResult(self.name, {"report": report, "review": review}, markdown, model_used, self.notes)
