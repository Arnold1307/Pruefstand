"""Akzeptanzkriterien-Abdeckung aus Testbelegen (Phase 4, Task 11).

Prüft geänderte Testdateien auf Referenzen zu Akzeptanzkriterien (z. B. AC-1 im Testnamen oder Kommentar).
Kriterien ohne Beleg sind 'nicht belegt'. Kriterien mit critical: true ohne Beleg erzeugen Befunde.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

from pruefstand.spec import Criterion, Spec


@dataclass(frozen=True)
class CoverageRow:
    ac_id: str
    status: str  # "belegt" | "nicht belegt"
    evidence: str | None = None
    description: str = ""
    critical: bool = False


def _build_id_regex(ac_id: str) -> re.Pattern[str]:
    """Build a regex matching the criterion ID in camelCase, snake_case or hyphenated format."""
    flexible = re.escape(ac_id).replace(r"\-", r"[-_]?")
    return re.compile(rf"(?:\b|_){flexible}(?:\b|_)", re.IGNORECASE)


def coverage(
    spec: dict[str, Any] | Spec,
    changed_files: list[Path | str],
    repo_root: Path | str | None = None,
) -> list[CoverageRow]:
    """Calculate acceptance criteria coverage from changed files."""
    if isinstance(spec, Spec):
        criteria = spec.criteria
    elif isinstance(spec, dict):
        raw = spec.get("acceptance_criteria", spec.get("criteria", []))
        criteria = tuple(
            c if isinstance(c, Criterion) else Criterion(
                id=c["id"],
                description=c.get("description", ""),
                critical=c.get("critical", False),
            )
            for c in raw
        )
    else:
        criteria = ()

    repo_path = Path(repo_root).resolve() if repo_root else None
    existing_files: list[Path] = []
    for f in changed_files:
        p = Path(f)
        if not p.is_absolute() and repo_path:
            p = repo_path / p
        if p.is_file():
            existing_files.append(p)

    rows: list[CoverageRow] = []
    for criterion in criteria:
        regex = _build_id_regex(criterion.id)
        found_evidence: str | None = None

        for file_path in existing_files:
            try:
                content = file_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            for lineno, line in enumerate(content.splitlines(), start=1):
                if regex.search(line):
                    if repo_path:
                        try:
                            display_path = file_path.resolve().relative_to(repo_path).as_posix()
                        except ValueError:
                            display_path = file_path.as_posix()
                    else:
                        display_path = file_path.as_posix()
                    found_evidence = f"{display_path}:{lineno}"
                    break
            if found_evidence:
                break

        status = "belegt" if found_evidence else "nicht belegt"
        rows.append(
            CoverageRow(
                ac_id=criterion.id,
                status=status,
                evidence=found_evidence,
                description=criterion.description,
                critical=criterion.critical,
            )
        )

    return rows


def coverage_findings(rows: list[CoverageRow]) -> list[dict[str, Any]]:
    """Produce security/gate-compatible findings for uncovered critical acceptance criteria."""
    findings: list[dict[str, Any]] = []
    for row in rows:
        if row.critical and row.status == "nicht belegt":
            findings.append({
                "rule_id": "uncovered-critical-criterion",
                "category": "test",
                "severity": "high",
                "title": f"Kritisches Akzeptanzkriterium {row.ac_id} nicht belegt",
                "file": "spec",
                "line": None,
                "evidence": f"Kriterium {row.ac_id} ({row.description}) hat keinen Testbeleg in den geänderten Dateien",
                "explanation": f"Akzeptanzkriterium {row.ac_id} ist als kritisch markiert, wird jedoch in keiner geänderten Testdatei referenziert.",
            })
    return findings
