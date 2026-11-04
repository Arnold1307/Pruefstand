"""``ask`` – free-text question about the MR (cf. PR-Agent's PRQuestions)."""

from __future__ import annotations

from ..diff_scan import contains_secret_indicators
from ..integrations import IntegrationError
from ..markdown import render_answer
from .base import BaseTool, InvalidModelItem, ToolResult, safe_text

MAX_QUESTION = 2_000


class PRQuestions(BaseTool):
    name = "ask"
    section = "pr_questions"

    def run(self) -> ToolResult:
        question = " ".join(self.args).strip()
        if not question:
            raise ValueError("ask needs a question, e.g. ask \"Welche Fehlerfälle fehlen?\"")
        if len(question) > MAX_QUESTION:
            raise ValueError(f"question exceeds {MAX_QUESTION} characters")
        if contains_secret_indicators(question):
            raise ValueError("question contains a possible secret; remove it before asking")
        answer = ""
        model_used = False
        if self.model_ready():
            raw = self.ask_model(question=question)
            try:
                answer = safe_text(raw.get("answer"), "answer", 8_000)
            except InvalidModelItem as exc:
                raise IntegrationError("model answer failed validation") from exc
            model_used = True
        else:
            self.notes.append("`ask` benötigt die freigegebene Modellverarbeitung.")
        data = {"project": self.mr.project, "commit_sha": self.mr.commit_sha,
                "question": question, "answer": answer}
        return ToolResult(self.name, data, render_answer(data, self.notes, model_used), model_used, self.notes)
