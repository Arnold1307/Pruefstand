"""``describe`` – MR summary and walkthrough (cf. PR-Agent's PRDescription).

The result is a local artifact; the MR title and description are never changed.
"""

from __future__ import annotations

import re
from typing import Any

from ..integrations import IntegrationError
from ..markdown import render_description
from .base import BaseTool, InvalidModelItem, ToolResult, safe_text

_DOC = re.compile(r"\.(md|rst|adoc|txt)$|(^|/)docs?/", re.IGNORECASE)
_TEST = re.compile(r"(^|/)(tests?|spec)(/|$)|test_|_test\.|Test\.|\.spec\.")
_CONFIG = re.compile(r"\.(ya?ml|toml|ini|cfg|json|properties|env\.example)$|(^|/)Dockerfile$|\.gitlab-ci", re.IGNORECASE)


class PRDescription(BaseTool):
    name = "describe"
    section = "pr_description"

    def _heuristic(self) -> dict[str, Any]:
        types = []
        paths = [p.path for p in self.patches]
        if any(_TEST.search(p) for p in paths):
            types.append("Tests")
        if any(_DOC.search(p) for p in paths):
            types.append("Dokumentation")
        if any(_CONFIG.search(p) for p in paths):
            types.append("Konfiguration")
        added, removed = sum(p.added for p in self.patches), sum(p.removed for p in self.patches)
        labels = self.settings.get(self.section, "custom_labels")
        types = [t for t in (types or ["Sonstiges"]) if t in labels]
        return {
            "title": self.mr.title if self.settings.get(self.section, "generate_title") else "",
            "type": types,
            "description": f"{len(self.patches)} Datei(en) geändert, +{added}/-{removed} Zeilen.",
            "files": [{"path": p.path, "summary": "gelöscht" if p.is_deleted else
                       ("neu" if p.is_new else ("binär" if p.is_binary else "geändert")),
                       "added": p.added, "removed": p.removed} for p in self.patches]
            if self.settings.get(self.section, "enable_walkthrough") else [],
        }

    def run(self) -> ToolResult:
        data = self._heuristic()
        model_used = False
        if self.model_ready():
            raw = self.ask_model(labels=", ".join(self.settings.get(self.section, "custom_labels")))
            model_used = True
            try:
                if self.settings.get(self.section, "generate_title"):
                    data["title"] = safe_text(raw.get("title"), "title", 300)
                data["description"] = safe_text(raw.get("description"), "description", 4_000)
            except InvalidModelItem as exc:
                raise IntegrationError("model description failed validation") from exc
            types = raw.get("type")
            if isinstance(types, list):
                labels = self.settings.get(self.section, "custom_labels")
                data["type"] = [t for t in labels if t in types] or data["type"]
            summaries: dict[str, str] = {}
            for item in raw.get("files", []) if isinstance(raw.get("files"), list) else []:
                try:
                    if isinstance(item, dict) and item.get("path") in self.diff_paths:
                        summaries[item["path"]] = safe_text(item.get("summary"), "summary", 500)
                except InvalidModelItem:
                    continue
            for entry in data["files"]:
                entry["summary"] = summaries.get(entry["path"], entry["summary"])
        markdown = render_description(data, self.notes, model_used)
        return ToolResult(self.name, {"project": self.mr.project, "commit_sha": self.mr.commit_sha,
                                      "description": data}, markdown, model_used, self.notes)
