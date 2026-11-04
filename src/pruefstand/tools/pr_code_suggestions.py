"""``improve`` – concrete code suggestions (cf. PR-Agent's PRCodeSuggestions).

Suggestions are rendered locally; nothing is committed or posted to GitLab.
"""

from __future__ import annotations

import json
from typing import Any

from ..integrations import IntegrationError
from ..markdown import render_suggestions
from .base import BaseTool, InvalidModelItem, ToolResult, safe_text

LABELS = {"possible bug", "security", "performance", "maintainability", "tests", "other"}
MAX_SPAN = 200


class PRCodeSuggestions(BaseTool):
    name = "improve"
    section = "pr_code_suggestions"

    def _validate(self, raw: dict[str, Any]) -> list[dict[str, Any]]:
        items = raw.get("suggestions", [])
        if not isinstance(items, list):
            raise IntegrationError("model returned an invalid suggestions list")
        added_by_file = {p.path: p.added_lines() for p in self.patches}
        result, dropped = [], 0
        for item in items[:self.settings.get(self.section, "num_code_suggestions")]:
            try:
                if not isinstance(item, dict):
                    raise InvalidModelItem("suggestion must be an object")
                file = item.get("file")
                start, end = item.get("start_line"), item.get("end_line", item.get("start_line"))
                if (not isinstance(file, str) or file not in added_by_file
                        or not isinstance(start, int) or isinstance(start, bool)
                        or not isinstance(end, int) or isinstance(end, bool)
                        or start not in added_by_file[file] or not start <= end <= start + MAX_SPAN):
                    raise InvalidModelItem("suggestion must start on an added line")
                label = item.get("label") if item.get("label") in LABELS else "other"
                result.append({
                    "file": file, "start_line": start, "end_line": end, "label": label,
                    "summary": safe_text(item.get("summary"), "summary", 1_000),
                    "existing_code": safe_text(item.get("existing_code"), "existing_code", 4_000),
                    "improved_code": safe_text(item.get("improved_code"), "improved_code", 4_000),
                })
            except InvalidModelItem:
                dropped += 1
        if dropped:
            self.notes.append(f"{dropped} Vorschlag/Vorschläge verworfen (ungültige Zeile, Format oder mögliches Secret).")
        return result

    def _reflect(self, suggestions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Second model call scores each suggestion 0–10 (cf. PR-Agent's self-reflection).

        Suggestions without a valid score are kept unscored rather than trusted
        or silently removed; those below the threshold are dropped.
        """
        raw = self.ask_model("reflect_instructions",
                             suggestions=json.dumps(suggestions, ensure_ascii=False, indent=1))
        scores: dict[int, tuple[int, str]] = {}
        for item in raw.get("scores", []) if isinstance(raw.get("scores"), list) else []:
            if not isinstance(item, dict):
                continue
            index, score = item.get("index"), item.get("score")
            if (isinstance(index, int) and not isinstance(index, bool) and 0 <= index < len(suggestions)
                    and isinstance(score, int) and not isinstance(score, bool) and 0 <= score <= 10):
                try:
                    why = safe_text(item.get("why", ""), "why", 500, allow_empty=True)
                except InvalidModelItem:
                    why = ""
                scores.setdefault(index, (score, why))
        threshold = self.settings.get(self.section, "suggestions_score_threshold")
        kept, dropped = [], 0
        for index, suggestion in enumerate(suggestions):
            score, why = scores.get(index, (None, ""))
            if score is not None and score < threshold:
                dropped += 1
                continue
            kept.append({**suggestion, "score": score, "score_why": why})
        if dropped:
            self.notes.append(f"{dropped} Vorschlag/Vorschläge nach Self-Reflection unter Schwelle {threshold} verworfen.")
        if len(scores) < len(suggestions):
            self.notes.append(f"{len(suggestions) - len(scores)} Vorschlag/Vorschläge ohne gültige Bewertung.")
        kept.sort(key=lambda s: -(s["score"] if s["score"] is not None else -1))
        return kept

    def run(self) -> ToolResult:
        suggestions: list[dict[str, Any]] = []
        model_used = False
        if self.model_ready():
            focus = ("Nur Vorschläge mit funktionaler Wirkung (Fehler, Sicherheit, Robustheit), keine Stilfragen."
                     if self.settings.get(self.section, "focus_only_on_problems") else "")
            raw = self.ask_model(num_code_suggestions=self.settings.get(self.section, "num_code_suggestions"),
                                 focus_rule=focus)
            suggestions = self._validate(raw)
            model_used = True
            if suggestions and self.settings.get(self.section, "self_reflection"):
                suggestions = self._reflect(suggestions)
        else:
            self.notes.append("`improve` benötigt die freigegebene Modellverarbeitung.")
        data = {"project": self.mr.project, "commit_sha": self.mr.commit_sha, "suggestions": suggestions}
        return ToolResult(self.name, data, render_suggestions(data, self.notes, model_used), model_used, self.notes)
