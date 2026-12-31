"""``update_changelog`` – changelog draft (cf. PR-Agent's PRUpdateChangelog).

PR-Agent can commit the entry to CHANGELOG.md. Prüfstand only renders a draft
for a human to copy; no file in the repository is changed.
"""

from __future__ import annotations

from ..diff_scan import contains_secret_indicators
from ..markdown import render_changelog
from .base import BaseTool, InvalidModelItem, ToolResult, safe_text

SECTIONS = ("Added", "Changed", "Fixed", "Removed", "Security", "Deprecated")
MAX_ENTRIES = 10


class PRUpdateChangelog(BaseTool):
    name = "update_changelog"
    section = "pr_update_changelog"

    def run(self) -> ToolResult:
        section, entries = "Changed", []
        model_used = False
        if self.model_ready():
            raw = self.ask_model()
            model_used = True
            if raw.get("section") in SECTIONS:
                section = raw["section"]
            dropped = 0
            for entry in raw.get("entries", [])[:MAX_ENTRIES] if isinstance(raw.get("entries"), list) else []:
                try:
                    entries.append(safe_text(entry, "entry", 300).replace("\n", " ").lstrip("-* "))
                except InvalidModelItem:
                    dropped += 1
            if dropped:
                self.notes.append(f"{dropped} Changelog-Eintrag/Einträge verworfen (ungültig oder mögliches Secret).")
        elif self.mr.title.strip() and not contains_secret_indicators(self.mr.title):
            entries = [self.mr.title.strip().replace("\n", " ")[:300]]
            self.notes.append("Ohne Modell wird nur der MR-Titel als Entwurf übernommen.")
        else:
            self.notes.append("`update_changelog` benötigt einen MR-Titel oder die freigegebene Modellverarbeitung.")
        data = {"project": self.mr.project, "commit_sha": self.mr.commit_sha,
                "changelog": {"section": section, "entries": entries}}
        return ToolResult(self.name, data, render_changelog(data["changelog"], self.notes, model_used),
                          model_used, self.notes)
