"""Command dispatcher (cf. PR-Agent's pr_agent/agent/pr_agent.py)."""

from __future__ import annotations

from typing import Any

from .ai_handler import AiHandler
from .config import Settings
from .git_providers import MergeRequest
from .integrations import configured_context
from .markdown import render_help
from .tools import PRCodeSuggestions, PRCompliance, PRDescription, PRQuestions, PRReviewer, PRUpdateChangelog, ToolResult
from .tools.base import BaseTool, ContextLoader

COMMANDS: dict[str, type[BaseTool]] = {
    "review": PRReviewer,
    "describe": PRDescription,
    "improve": PRCodeSuggestions,
    "ask": PRQuestions,
    "update_changelog": PRUpdateChangelog,
    "compliance": PRCompliance,
}
PURPOSES = {
    "review": "Strukturiertes Review: Aufwand, Tests, Sicherheit, belegte Befunde (schema-v2-Bericht)",
    "describe": "Titelvorschlag, Typ/Labels, Zusammenfassung und Datei-Walkthrough",
    "improve": "Code-Vorschläge zu hinzugefügten Zeilen, mit Self-Reflection-Bewertung",
    "ask": "Frage zum MR beantworten, z. B. ask \"Welche Fälle fehlen?\"",
    "update_changelog": "Changelog-Entwurf (CHANGELOG.md wird nicht geändert)",
    "compliance": "Team-Checkliste prüfen (--checklist datei.toml); Muster-Regeln auch ohne Modell",
    "help": "Diese Übersicht",
}
ALIASES = {"review_pr": "review", "describe_pr": "describe", "improve_code": "improve", "answer": "ask",
           "changelog": "update_changelog"}


def resolve_command(command: str) -> str:
    name = command.strip().lstrip("/").lower()
    name = ALIASES.get(name, name)
    if name not in COMMANDS and name != "help":
        raise ValueError(f"unknown command {command!r}; available: {', '.join([*COMMANDS, 'help'])}")
    return name


def help_text() -> str:
    return render_help(list(PURPOSES.items()))


def run_command(command: str, mr: MergeRequest, settings: Settings, handler: AiHandler | None,
                *, args: list[str] | None = None, options: dict[str, Any] | None = None,
                context_loader: ContextLoader = configured_context) -> ToolResult:
    name = resolve_command(command)
    if name == "help":
        return ToolResult("help", {"commands": PURPOSES}, help_text(), False)
    return COMMANDS[name](mr, settings, handler, context_loader=context_loader, args=args,
                          options=options).run()
