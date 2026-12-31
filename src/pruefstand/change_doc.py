"""Change-Dokumentation für Pull Requests (Phase 5, Task 14).

Erzeugt deterministische Markdown-Berichte über geänderte Komponenten,
Akzeptanzkriterien-Abdeckung und Befunde mit Belegen.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath
import re
from typing import Any

from pruefstand.spec_coverage import CoverageRow


def escape_markdown(text: str) -> str:
    """Escape markdown special characters in arbitrary text (Review-Fokus 4)."""
    chars = [
        ("\\", "\\\\"),
        ("_", r"\_"),
        ("*", r"\*"),
        ("[", r"\["),
        ("]", r"\]"),
        ("`", r"\`"),
        ("|", r"\|"),
    ]
    result = text
    for char, replacement in chars:
        result = result.replace(char, replacement)
    return result


def _mermaid_id(name: str) -> str:
    """Sanitize name to a safe Mermaid identifier."""
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", name)
    if not cleaned or not cleaned[0].isalpha():
        cleaned = "n_" + cleaned
    return cleaned


def render_dependency_diagram(
    before: set[tuple[str, str]],
    after: set[tuple[str, str]],
) -> str:
    """Render a Mermaid flowchart LR diagram for changed dependencies."""
    added = sorted(after - before)
    removed = sorted(before - after)

    if not added and not removed:
        return "_Keine Änderungen an den Modul-Abhängigkeiten._"

    lines: list[str] = [
        "```mermaid",
        "flowchart LR",
        "  classDef added stroke:#2ea44f,stroke-width:2px;",
        "  classDef removed stroke:#cb2431,stroke-width:2px,stroke-dasharray: 5 5;",
    ]

    all_nodes: dict[str, str] = {}
    for src, dst in added + removed:
        all_nodes[src] = _mermaid_id(src)
        all_nodes[dst] = _mermaid_id(dst)

    for raw_label in sorted(all_nodes.keys()):
        nid = all_nodes[raw_label]
        safe_label = raw_label.replace('"', '\\"')
        lines.append(f'  {nid}["{safe_label}"]')

    for src, dst in added:
        src_id = all_nodes[src]
        dst_id = all_nodes[dst]
        lines.append(f"  {src_id} -->|hinzugefügt| {dst_id}")

    for src, dst in removed:
        src_id = all_nodes[src]
        dst_id = all_nodes[dst]
        lines.append(f"  {src_id} -.->|entfernt| {dst_id}")

    lines.append("```")
    return "\n".join(lines)


def render_change_doc(
    diff_stats: dict[str, Any],
    import_edges_before: set[tuple[str, str]],
    import_edges_after: set[tuple[str, str]],
    coverage: list[CoverageRow],
    findings: list[dict[str, Any]],
) -> str:
    """Render deterministic PR change documentation in GitHub Flavored Markdown."""
    lines: list[str] = ["# Change-Dokumentation", ""]

    # 1. Zusammenfassung
    files_changed = diff_stats.get("files_changed", len(diff_stats.get("files", [])))
    additions = diff_stats.get("additions", 0)
    deletions = diff_stats.get("deletions", 0)

    belegt_count = sum(1 for c in coverage if c.status == "belegt")
    total_criteria = len(coverage)
    findings_count = len(findings)

    lines.append("## Zusammenfassung")
    lines.append("")
    lines.append(f"- **Geänderte Dateien:** {files_changed} (+{additions} / -{deletions})")
    lines.append(f"- **Akzeptanzkriterien:** {belegt_count}/{total_criteria} belegt")
    lines.append(f"- **Befunde:** {findings_count}")
    lines.append("")

    # 2. Abhängigkeitsdiagramm
    lines.append("## Abhängigkeitsänderungen")
    lines.append("")
    lines.append(render_dependency_diagram(import_edges_before, import_edges_after))
    lines.append("")

    # 2. Geänderte Komponenten nach Paket gruppiert
    lines.append("## Geänderte Komponenten")
    lines.append("")
    raw_files = sorted(str(f) for f in diff_stats.get("files", []))
    if raw_files:
        packages: dict[str, list[str]] = defaultdict(list)
        for f in raw_files:
            posix_path = PurePosixPath(f)
            pkg = posix_path.parent.as_posix()
            packages[pkg].append(posix_path.name)

        for pkg in sorted(packages.keys()):
            lines.append(f"### `{escape_markdown(pkg)}/`")
            for filename in sorted(packages[pkg]):
                lines.append(f"- `{escape_markdown(filename)}`")
            lines.append("")
    else:
        lines.append("_Keine Dateien geändert._")
        lines.append("")

    # 3. Test- und Akzeptanzkriterien-Abdeckung
    lines.append("## Test- und Akzeptanzkriterien-Abdeckung")
    lines.append("")
    if coverage:
        lines.append(
            "_Hinweis: „belegt“ kennzeichnet das Vorkommen der Kriterien-ID im Testcode "
            "(Namens- und Textabgleich); dies ist kein semantischer Beweis für die inhaltliche Testabdeckung._"
        )
        lines.append("")
        lines.append("| Kriterium | Status | Beleg | Kritisch | Beschreibung |")
        lines.append("| :--- | :--- | :--- | :---: | :--- |")
        sorted_coverage = sorted(coverage, key=lambda c: c.ac_id)
        for row in sorted_coverage:
            status_badge = "✅ belegt" if row.status == "belegt" else "⚠️ nicht belegt"
            evidence_str = f"`{escape_markdown(row.evidence)}`" if row.evidence else "-"
            crit_badge = "Ja" if row.critical else "Nein"
            desc = escape_markdown(row.description)
            lines.append(
                f"| `{escape_markdown(row.ac_id)}` | {status_badge} | {evidence_str} | {crit_badge} | {desc} |"
            )
        lines.append("")
    else:
        lines.append("_Keine Spezifikationskriterien hinterlegt._")
        lines.append("")

    # 4. Befunde mit Belegen
    lines.append("## Befunde")
    lines.append("")
    if findings:
        lines.append("| Kategorie | Regel | Schweregrad | Ort | Beleg |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        sorted_findings = sorted(
            findings,
            key=lambda f: (
                str(f.get("file", "")),
                int(f.get("line") or 0),
                str(f.get("rule_id", "")),
            ),
        )
        for f in sorted_findings:
            category = escape_markdown(str(f.get("category", "")))
            rule_id = escape_markdown(str(f.get("rule_id", "")))
            severity = escape_markdown(str(f.get("severity", "")))
            loc = f"{f.get('file', '')}:{f.get('line', '')}"
            loc_str = f"`{escape_markdown(loc)}`" if loc != ":" else "-"
            evidence = escape_markdown(str(f.get("evidence", "")))
            evidence_str = f"`{evidence}`" if evidence else "-"
            lines.append(
                f"| {category} | `{rule_id}` | {severity} | {loc_str} | {evidence_str} |"
            )
        lines.append("")
    else:
        lines.append("Keine Befunde festgestellt.")
        lines.append("")

    return "\n".join(lines)
