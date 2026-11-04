"""Markdown rendering for tool results (cf. PR-Agent's convert_to_markdown).

Output is written locally only. Model-provided text is HTML-escaped so a
viewer that renders Markdown cannot be tricked into active content.
"""

from __future__ import annotations

import html
from typing import Any

_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_SEVERITY_LABEL = {"critical": "Kritisch", "high": "Hoch", "medium": "Mittel", "low": "Niedrig", "info": "Info"}


def esc(value: Any) -> str:
    return html.escape(str(value), quote=False)


def cell(value: Any) -> str:
    return esc(value).replace("|", "\\|").replace("\r", " ").replace("\n", "<br>")


def code_block(value: str) -> str:
    fence = "```"
    while fence in value:
        fence += "`"
    return f"{fence}\n{value}\n{fence}"


def notes_section(notes: list[str]) -> list[str]:
    if not notes:
        return []
    return ["", "### Hinweise", *[f"- {esc(note)}" for note in notes]]


def footer(model_used: bool) -> list[str]:
    source = "lokale Heuristik + Modell" if model_used else "nur lokale Heuristik"
    return ["", "---", f"<sub>Prüfstand (read-only) · Quelle: {source} · "
            "Befunde sind Hinweise für den menschlichen Review, keine Freigabe.</sub>"]


def render_review(report: dict[str, Any], review: dict[str, Any], notes: list[str], model_used: bool) -> str:
    effort = review["estimated_effort"]
    lines = ["## Prüfstand-Review", "", "| Aspekt | Ergebnis |", "| --- | --- |"]
    if review.get("estimated_effort") is not None:
        lines.append(f"| ⏱️ Geschätzter Review-Aufwand | {effort}/5 {'🔵' * effort}{'⚪' * (5 - effort)} "
                     f"({cell(review['effort_source'])}) |")
    if review.get("relevant_tests") is not None:
        lines.append(f"| 🧪 Relevante Tests | {cell(review['relevant_tests'])} |")
    if review.get("security_concerns") is not None:
        lines.append(f"| 🔒 Sicherheitsbedenken | {cell(review['security_concerns'])} |")
    lines.append(f"| 📄 Commit | `{cell(report['commit_sha'])}` |")
    if review.get("summary"):
        lines += ["", "### Zusammenfassung", esc(review["summary"])]
    findings = sorted(report["findings"], key=lambda f: (_SEVERITY_ORDER[f["severity"]], f["file"], f["line"] or 0))
    lines += ["", f"### Wichtige Befunde ({len(findings)})"]
    if not findings:
        lines.append("Keine Befunde mit Beleg.")
    for finding in findings:
        location = f"{finding['file']}:{finding['line']}" if finding["line"] else finding["file"]
        lines += [
            "",
            f"<details><summary><strong>[{_SEVERITY_LABEL[finding['severity']]}] {esc(finding['title'])}</strong>"
            f" · <code>{esc(location)}</code></summary>",
            "",
            f"- Regel: `{cell(finding['rule_id'])}` · Kategorie: {cell(finding['category'])} · "
            f"Konfidenz: {finding['confidence']:.2f} (nicht kalibriert)",
            f"- {esc(finding['explanation'])}",
            f"- _Beleg:_ {esc(finding['evidence']) or 'kein Beleg angegeben'}",
            "",
            "</details>",
        ]
    return "\n".join(lines + notes_section(notes) + footer(model_used)) + "\n"


def render_description(data: dict[str, Any], notes: list[str], model_used: bool) -> str:
    lines = ["## Prüfstand-Beschreibung"]
    if data.get("title"):
        lines += ["", f"**Titelvorschlag:** {esc(data['title'])}"]
    if data.get("type"):
        lines += ["", "**Typ / Label-Vorschläge (nicht gesetzt):** " + ", ".join(esc(t) for t in data["type"])]
    if data.get("description"):
        lines += ["", "### Zusammenfassung", esc(data["description"])]
    if data.get("files"):
        lines += ["", "### Walkthrough", "", "| Datei | Änderung | +/- |", "| --- | --- | --- |"]
        for item in data["files"]:
            lines.append(f"| `{cell(item['path'])}` | {cell(item['summary'])} | "
                         f"+{item['added']}/-{item['removed']} |")
    return "\n".join(lines + notes_section(notes) + footer(model_used)) + "\n"


def render_suggestions(data: dict[str, Any], notes: list[str], model_used: bool) -> str:
    suggestions = data["suggestions"]
    lines = ["## Prüfstand-Verbesserungsvorschläge", ""]
    if not suggestions:
        lines.append("Keine Vorschläge.")
    else:
        lines += ["| Kategorie | Vorschlag | Ort | Bewertung |", "| --- | --- | --- | --- |"]
        for s in suggestions:
            score = s.get("score")
            lines.append(f"| {cell(s['label'])} | {cell(s['summary'])} | "
                         f"`{cell(s['file'])}:{s['start_line']}-{s['end_line']}` | "
                         f"{'–' if score is None else f'{score}/10'} |")
        for index, s in enumerate(suggestions, start=1):
            lines += ["", f"<details><summary>{index}. {esc(s['summary'])}</summary>", ""]
            if s.get("score_why"):
                lines += [f"_Bewertung:_ {esc(s['score_why'])}", ""]
            lines += ["**Bisher:**", code_block(s["existing_code"]), "",
                      "**Vorschlag:**", code_block(s["improved_code"]), "", "</details>"]
    lines += ["", "_Vorschläge werden nicht automatisch angewendet oder als MR-Kommentar veröffentlicht._"]
    return "\n".join(lines + notes_section(notes) + footer(model_used)) + "\n"


def render_changelog(data: dict[str, Any], notes: list[str], model_used: bool) -> str:
    lines = ["## Prüfstand-Changelog-Entwurf", ""]
    if data["entries"]:
        lines += [code_block("\n".join([f"### {data['section']}", *[f"- {e}" for e in data["entries"]]]))]
    else:
        lines.append("Kein Entwurf.")
    lines += ["", "_Entwurf zum manuellen Übernehmen; CHANGELOG.md wird nicht verändert._"]
    return "\n".join(lines + notes_section(notes) + footer(model_used)) + "\n"


_STATUS_ICON = {"erfüllt": "✅", "verletzt": "❌", "nicht prüfbar": "⚪"}


def render_compliance(compliance: list[dict[str, Any]], report: dict[str, Any], notes: list[str],
                      model_used: bool) -> str:
    lines = ["## Prüfstand-Compliance", "", "| Regel | Status | Quelle |", "| --- | --- | --- |"]
    for item in compliance:
        lines.append(f"| `{cell(item['id'])}` {cell(item['title'])} | "
                     f"{_STATUS_ICON[item['status']]} {cell(item['status'])} | {cell(item['source'])} |")
    violations = [f for f in report["findings"] if f["id"].startswith("PS-CMP-")]
    if violations:
        lines += ["", f"### Belegstellen ({len(violations)})"]
        for f in sorted(violations, key=lambda f: (f["rule_id"], f["file"], f["line"] or 0)):
            lines.append(f"- `{cell(f['rule_id'])}` · <code>{esc(f['file'])}:{f['line']}</code> – {esc(f['evidence'])}")
    secrets = len(report["findings"]) - len(violations)
    if secrets:
        lines += ["", f"Zusätzlich {secrets} lokale(r) Secret-Fund(e); Details mit `review`."]
    lines += ["", "_„erfüllt“ vom Modell ist eine Einschätzung, kein Nachweis; „nicht prüfbar“ heißt: menschlich prüfen._"]
    return "\n".join(lines + notes_section(notes) + footer(model_used)) + "\n"


def render_help(commands: list[tuple[str, str]]) -> str:
    lines = ["## Prüfstand-Agent – Befehle", "", "| Befehl | Zweck |", "| --- | --- |"]
    lines += [f"| `{cell(name)}` | {cell(purpose)} |" for name, purpose in commands]
    lines += ["", "Einstellungen: `--abschnitt.schluessel=wert` oder `.pruefstand.toml` "
              "(siehe `src/pruefstand/settings/configuration.toml`).",
              "Alle Befehle lesen nur; Ergebnisse werden nie in GitLab veröffentlicht."]
    return "\n".join(lines) + "\n"


def render_answer(data: dict[str, Any], notes: list[str], model_used: bool) -> str:
    lines = ["## Prüfstand-Antwort", "", f"**Frage:** {esc(data['question'])}", ""]
    lines.append(esc(data["answer"]) if data.get("answer") else "Keine Antwort (Modell nicht verfügbar).")
    return "\n".join(lines + notes_section(notes) + footer(model_used)) + "\n"
