"""``compliance`` – check an MR against a team checklist (cf. PR-Agent's compliance tool).

The checklist is a TOML file supplied by the operator (``--checklist`` or
``PRUEFSTAND_COMPLIANCE_FILE``), never by repository settings, because its
content is sent to the model. Optional regex ``pattern`` rules are evaluated
deterministically on added lines, so the command is useful without a model.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from ..config import ConfigError, _load_toml
from ..diff_scan import contains_secret_indicators
from ..markdown import render_compliance
from ..report import CATEGORIES, MAX_FINDINGS, SEVERITIES, validate_report
from .base import BaseTool, InvalidModelItem, ToolResult, safe_text

MAX_RULES = 50
MAX_PATTERN = 200
MAX_LINE_SCAN = 2_000
_RULE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
_RULE_KEYS = {"id", "title", "description", "category", "severity", "pattern"}
STATUSES = ("erfüllt", "verletzt", "nicht prüfbar")


def load_checklist(path: Path) -> list[dict[str, Any]]:
    data = _load_toml(path)
    if set(data) - {"rules"}:
        raise ConfigError("checklist may only contain [[rules]] tables")
    rules = data.get("rules")
    if not isinstance(rules, list) or not 1 <= len(rules) <= MAX_RULES:
        raise ConfigError(f"checklist needs 1–{MAX_RULES} [[rules]] entries")
    result, seen = [], set()
    for index, rule in enumerate(rules):
        prefix = f"rules[{index}]"
        if not isinstance(rule, dict) or set(rule) - _RULE_KEYS:
            raise ConfigError(f"{prefix} has unknown fields")
        rule_id, title = rule.get("id"), rule.get("title")
        if not isinstance(rule_id, str) or not _RULE_ID.fullmatch(rule_id) or rule_id in seen:
            raise ConfigError(f"{prefix}.id must be a unique kebab-case id")
        if not isinstance(title, str) or not 0 < len(title) <= 200:
            raise ConfigError(f"{prefix}.title must be 1–200 characters")
        description = rule.get("description", "")
        category, severity = rule.get("category", "other"), rule.get("severity", "medium")
        if not isinstance(description, str) or len(description) > 2_000:
            raise ConfigError(f"{prefix}.description must be at most 2000 characters")
        if category not in CATEGORIES or severity not in SEVERITIES:
            raise ConfigError(f"{prefix} has an unsupported category or severity")
        pattern = rule.get("pattern")
        compiled = None
        if pattern is not None:
            if not isinstance(pattern, str) or not 0 < len(pattern) <= MAX_PATTERN:
                raise ConfigError(f"{prefix}.pattern must be 1–{MAX_PATTERN} characters")
            try:
                compiled = re.compile(pattern)
            except re.error as exc:
                raise ConfigError(f"{prefix}.pattern is not a valid regular expression") from exc
        seen.add(rule_id)
        result.append({"id": rule_id, "title": title, "description": description,
                       "category": category, "severity": severity, "pattern": compiled})
    return result


def _finding_id(rule: str, file: str, line: int) -> str:
    return "PS-CMP-" + hashlib.sha256(f"{rule}:{file}:{line}".encode("utf-8")).hexdigest()[:12]


class PRCompliance(BaseTool):
    name = "compliance"
    section = "pr_compliance"

    def _finding(self, rule: dict[str, Any], file: str, line: int, explanation: str, evidence: str,
                 confidence: float) -> dict[str, Any]:
        return {"id": _finding_id(rule["id"], file, line), "rule_id": rule["id"], "file": file, "line": line,
                "category": rule["category"], "severity": rule["severity"], "confidence": confidence,
                "title": f"Team-Regel verletzt: {rule['title']}", "explanation": explanation,
                "evidence": evidence, "status": "open"}

    def _deterministic(self, rules: list[dict[str, Any]], status: dict[str, dict[str, str]],
                       findings: list[dict[str, Any]]) -> None:
        for rule in rules:
            if rule["pattern"] is None:
                continue
            hits = 0
            for patch in self.patches:
                for hunk in patch.hunks:
                    for line in hunk.lines:
                        if line.marker != "+" or not rule["pattern"].search(line.text[:MAX_LINE_SCAN]):
                            continue
                        if len(findings) >= MAX_FINDINGS:
                            raise ValueError(f"compliance check produces more than {MAX_FINDINGS} findings; aborted")
                        hits += 1
                        findings.append(self._finding(
                            rule, patch.path, line.new_line,
                            "Eine hinzugefügte Zeile passt auf das Muster dieser Team-Regel. Prüfe den Kontext.",
                            f"Muster der Regel {rule['id']} trifft auf {patch.path}:{line.new_line}. "
                            "Der Zeileninhalt wird nicht ausgegeben.", 0.7))
            status[rule["id"]] = ({"status": "verletzt", "source": f"Muster ({hits} Treffer)"} if hits else
                                  {"status": "nicht prüfbar", "source": "kein Muster-Treffer"})

    def _model(self, rules: list[dict[str, Any]], status: dict[str, dict[str, str]],
               findings: list[dict[str, Any]]) -> None:
        checklist = [{"id": r["id"], "title": r["title"], "description": r["description"]} for r in rules]
        raw = self.ask_model(checklist=json.dumps(checklist, ensure_ascii=False))
        by_id = {r["id"]: r for r in rules}
        added = {(p.path, n) for p in self.patches for n in p.added_lines()}
        unanchored = 0
        for item in raw.get("rules", []) if isinstance(raw.get("rules"), list) else []:
            if not isinstance(item, dict) or item.get("id") not in by_id or item.get("status") not in STATUSES:
                continue
            rule = by_id[item["id"]]
            if status[rule["id"]]["status"] == "verletzt":
                continue  # deterministic violation stays authoritative
            if item["status"] != "verletzt":
                status[rule["id"]] = {"status": item["status"], "source": "Modell"}
                continue
            try:
                file, line = item.get("file"), item.get("line")
                if not isinstance(line, int) or isinstance(line, bool) or (file, line) not in added:
                    raise InvalidModelItem("violation must cite an added line")
                if _finding_id(rule["id"], file, line) in {f["id"] for f in findings}:
                    continue
                findings.append(self._finding(
                    rule, file, line, safe_text(item.get("explanation"), "explanation", 2_000),
                    safe_text(item.get("evidence"), "evidence", 2_000), 0.6))
                status[rule["id"]] = {"status": "verletzt", "source": "Modell"}
            except InvalidModelItem:
                unanchored += 1
                status[rule["id"]] = {"status": "nicht prüfbar", "source": "Modell ohne gültigen Beleg"}
        if unanchored:
            self.notes.append(f"{unanchored} Modell-Verstoß/Verstöße ohne gültigen Zeilenbeleg als „nicht prüfbar“ gewertet.")

    def run(self) -> ToolResult:
        path = (self.options or {}).get("checklist")
        if not path:
            raise ValueError("compliance needs --checklist <file.toml> or PRUEFSTAND_COMPLIANCE_FILE")
        rules = load_checklist(Path(path))
        status = {r["id"]: {"status": "nicht prüfbar", "source": "nicht geprüft"} for r in rules}
        findings: list[dict[str, Any]] = list(self.scan["findings"])
        self._deterministic(rules, status, findings)
        model_used = False
        checklist_text = json.dumps([[r["title"], r["description"]] for r in rules], ensure_ascii=False)
        if contains_secret_indicators(checklist_text):
            self.notes.append("Mögliche Secrets in der Checkliste erkannt: keine Modellanfrage.")
        elif self.model_ready():
            self._model(rules, status, findings)
            model_used = True
        report = validate_report({"schema_version": 2, "project": self.mr.project,
                                  "commit_sha": self.mr.commit_sha,
                                  "rule_version": self.settings.get("config", "rule_version"),
                                  "findings": findings})
        compliance = [{"id": r["id"], "title": r["title"], **status[r["id"]]} for r in rules]
        markdown = render_compliance(compliance, report, self.notes, model_used)
        return ToolResult(self.name, {"report": report, "compliance": compliance}, markdown, model_used, self.notes)
