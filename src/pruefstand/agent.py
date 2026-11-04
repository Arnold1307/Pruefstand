"""Command dispatcher (cf. PR-Agent's pr_agent/agent/pr_agent.py)."""

from __future__ import annotations

from .ai_handler import AiHandler
from .config import Settings
from .git_providers import MergeRequest
from .integrations import configured_context
from .tools import PRCodeSuggestions, PRDescription, PRQuestions, PRReviewer, ToolResult
from .tools.base import BaseTool, ContextLoader

COMMANDS: dict[str, type[BaseTool]] = {
    "review": PRReviewer,
    "describe": PRDescription,
    "improve": PRCodeSuggestions,
    "ask": PRQuestions,
}
ALIASES = {"review_pr": "review", "describe_pr": "describe", "improve_code": "improve", "answer": "ask"}


def resolve_command(command: str) -> str:
    name = command.strip().lstrip("/").lower()
    name = ALIASES.get(name, name)
    if name not in COMMANDS:
        raise ValueError(f"unknown command {command!r}; available: {', '.join(COMMANDS)}")
    return name


def run_command(command: str, mr: MergeRequest, settings: Settings, handler: AiHandler | None,
                *, args: list[str] | None = None,
                context_loader: ContextLoader = configured_context) -> ToolResult:
    tool = COMMANDS[resolve_command(command)]
    return tool(mr, settings, handler, context_loader=context_loader, args=args).run()
