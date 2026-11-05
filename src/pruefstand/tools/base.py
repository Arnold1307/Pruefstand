"""Shared tool plumbing: secret gate, context loading, compression, model call."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from ..ai_handler import AiHandler
from ..config import Settings
from ..diff_scan import contains_secret_indicators, scan_unified_diff
from ..git_providers import MergeRequest
from ..integrations import MAX_CONTEXT_CHARS, IntegrationError, configured_context
from ..pr_processing import CompressedDiff, FilePatch, compress_diff, parse_unified_diff
from ..spec import spec_context_item

ContextLoader = Callable[[str], list[dict[str, str]]]
RULE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")


def is_int(value: Any) -> bool:
    """True for real integers; JSON booleans are not line numbers or scores."""
    return isinstance(value, int) and not isinstance(value, bool)


def stable_id(prefix: str, *parts: Any) -> str:
    """Deterministic finding ID, so repeated runs on the same snapshot agree."""
    digest = hashlib.sha256(":".join(map(str, parts)).encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{digest}"


class InvalidModelItem(ValueError):
    """One model-provided item failed validation and is dropped."""


@dataclass
class ToolResult:
    tool: str
    data: dict[str, Any]
    markdown: str
    model_used: bool
    notes: list[str] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        return {"tool": self.tool, "model_used": self.model_used, "notes": self.notes, **self.data}


def safe_text(value: Any, field_name: str, limit: int, *, allow_empty: bool = False) -> str:
    """Validate model text: string, bounded, and free of secret indicators."""
    if not isinstance(value, str):
        raise InvalidModelItem(f"{field_name} must be a string")
    value = value.strip()
    if not value and not allow_empty:
        raise InvalidModelItem(f"{field_name} must not be empty")
    if len(value) > limit:
        value = value[:limit].rstrip() + " …"
    if contains_secret_indicators(value):
        raise InvalidModelItem(f"{field_name} contains a possible secret")
    return value


class BaseTool:
    name = ""
    section = ""

    def __init__(self, mr: MergeRequest, settings: Settings, handler: AiHandler | None = None,
                 *, context_loader: ContextLoader = configured_context, args: list[str] | None = None,
                 options: dict[str, Any] | None = None) -> None:
        self.mr = mr
        self.settings = settings
        self.handler = handler
        self.context_loader = context_loader
        self.args = args or []
        self.options = options or {}
        self.notes: list[str] = []
        self.patches: list[FilePatch] = parse_unified_diff(mr.diff)
        self.scan = scan_unified_diff(mr.diff, project=mr.project, commit_sha=mr.commit_sha,
                                      rule_version=settings.get("config", "rule_version"))
        self.compressed: CompressedDiff | None = None
        self._context: list[dict[str, str]] = []

    def run(self) -> ToolResult:  # pragma: no cover - abstract
        raise NotImplementedError

    def model_ready(self) -> bool:
        """Apply all gates before anything leaves the machine."""
        if self.handler is None:
            self.notes.append("Modellverarbeitung ist deaktiviert (PRUEFSTAND_LLM_ENABLED); "
                              "nur deterministische Prüfungen wurden ausgeführt.")
            return False
        if (self.scan["findings"] or contains_secret_indicators(self.mr.diff)
                or contains_secret_indicators(self.mr.title) or contains_secret_indicators(self.mr.description)):
            self.notes.append("Mögliche Secrets im MR erkannt: Diff und Kontext wurden nicht an das Modell übertragen.")
            return False
        compression = self.settings.section("pr_compression")
        self.compressed = compress_diff(self.patches, max_chars=self.settings.get("config", "max_model_chars"),
                                        ignore_globs=compression["ignore_globs"],
                                        skip_deleted=compression["skip_deleted_files"])
        if self.compressed.skipped:
            self.notes.append(f"{len(self.compressed.skipped)} Datei(en) ausgelassen "
                              "(binär, gelöscht oder per ignore_globs ausgeschlossen).")
        if self.compressed.omitted:
            self.notes.append(f"{len(self.compressed.omitted)} Datei(en) passten nicht ins Zeichenbudget "
                              "und wurden vom Modell nicht geprüft: " + ", ".join(self.compressed.omitted[:20]))
        if not self.compressed.included:
            self.notes.append("Kein prüfbarer Diff im Zeichenbudget: keine Modellanfrage.")
            return False
        self._context = self.context_loader(f"{self.mr.project} review rules")
        spec = self.options.get("spec")
        if spec is not None:
            self._context.append(spec_context_item(spec))
        if sum(len(item.get("text", "")) for item in self._context) > MAX_CONTEXT_CHARS:
            raise IntegrationError("review context exceeds the configured limit")
        if any(contains_secret_indicators(item.get("text", "")) for item in self._context):
            self.notes.append("Mögliche Secrets im Team-Kontext erkannt: keine Modellanfrage.")
            return False
        return True

    def ask_model(self, prompt_key: str = "instructions", **instruction_values: Any) -> dict[str, Any]:
        assert self.handler is not None and self.compressed is not None
        section = self.settings.section(self.section) if self.section else {}
        omitted = ""
        if self.compressed.omitted:
            omitted = "Nicht im Prompt enthaltene Dateien: " + ", ".join(self.compressed.omitted)
        system = self.settings.render("common", "system",
                                      language=self.settings.get("config", "response_language"))
        user = "\n\n".join([
            self.settings.render("common", "user", title=self.mr.title or "-",
                                 description=self.mr.description or "-",
                                 source_branch=self.mr.source_branch or "-",
                                 target_branch=self.mr.target_branch or "-",
                                 context=json.dumps(self._context, ensure_ascii=False),
                                 diff=self.compressed.text, omitted=omitted),
            self.settings.render(self.section, prompt_key,
                                 extra_instructions=section.get("extra_instructions", ""),
                                 **instruction_values),
        ])
        result = self.handler.chat(system, user)
        if not isinstance(result, dict):
            raise IntegrationError("model returned an invalid structured response")
        return result

    @property
    def diff_paths(self) -> set[str]:
        return {patch.path for patch in self.patches}
