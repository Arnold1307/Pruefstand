"""Akzeptanzkriterien-Abdeckung aus Testbelegen (Phase 4, Task 11).

Ein Kriterium gilt als belegt, wenn eine **Testdatei** seine ID nennt. Andere Dateien zählen nicht, sonst
belegt die Spec sich selbst. Eindeutig ist nur die volle Referenz ``SPEC-21#AK-1``: ``AK-1`` allein kommt in
jeder Spec vor. Solche Treffer bleiben im Bericht sichtbar, gelten für den Release-Nachweis aber nicht.
Kritische Kriterien ohne Beleg erzeugen Befunde.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from pruefstand.spec import Criterion, Spec

_TEST_DIRS = {"test", "tests", "__tests__", "e2e", "integration_test", "inttest", "it"}
_TEST_NAME = re.compile(r"(?:^test_.*|.*[._-](?:test|tests|spec|e2e|cy)|.*(?:Test|Tests|IT|Spec))$")
_CODE_SUFFIXES = {".py", ".java", ".kt", ".kts", ".groovy", ".scala", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
                  ".go", ".rb", ".rs", ".cs", ".php", ".dart", ".swift", ".c", ".cc", ".cpp", ".feature", ".robot"}
_SKIPPED_DIRS = {"node_modules", "target", "build", "dist", "out", "vendor", "venv", "__pycache__", "coverage"}
MAX_TEST_FILES = 20_000


@dataclass(frozen=True)
class CoverageRow:
    ac_id: str
    status: str  # "belegt" | "nicht belegt"
    evidence: str | None = None
    description: str = ""
    critical: bool = False
    qualified: bool = False  # True: der Beleg nennt Spec und Kriterium, z. B. SPEC-21#AK-1


def is_test_file(path: Path | str) -> bool:
    """Whether a path (relative to the repository) looks like test code, across common languages."""
    pure = PurePosixPath(str(path).replace("\\", "/"))
    if pure.suffix.lower() not in _CODE_SUFFIXES:
        return False
    if pure.suffix.lower() in {".feature", ".robot"}:
        return True
    return any(part.lower() in _TEST_DIRS for part in pure.parts[:-1]) or bool(_TEST_NAME.match(pure.stem))


def find_test_files(root: Path | str) -> list[str]:
    """All test files below ``root`` as relative posix paths, sorted. Build output and dependencies are skipped."""
    base = Path(root)
    found: list[str] = []
    for folder, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in _SKIPPED_DIRS]
        for name in files:
            relative = (Path(folder) / name).relative_to(base).as_posix()
            if is_test_file(relative):
                found.append(relative)
        if len(found) > MAX_TEST_FILES:
            raise ValueError(f"more than {MAX_TEST_FILES} test files")
    return sorted(found)


def _build_id_regex(ac_id: str) -> re.Pattern[str]:
    """Build a regex matching the criterion ID in camelCase, snake_case or hyphenated format.

    Group ``ref`` holds the spec named in front of it (``SPEC-21#AK-1``), if any.
    """
    flexible = re.escape(ac_id).replace(r"\-", r"[-_]?")
    return re.compile(rf"(?:(?P<ref>[A-Za-z0-9][\w.-]*)#|(?<!#)(?:\b|_)){flexible}(?:\b|_)", re.IGNORECASE)


def _best_match(regex: re.Pattern[str], line: str, ref: str) -> str | None:
    """``"full"`` for this spec's reference, ``"bare"`` without a spec, None if only other specs are named."""
    kinds = set()
    for match in regex.finditer(line):
        named = match.group("ref")
        if named is None:
            kinds.add("bare")
        elif ref and named.lower() == ref.lower():
            kinds.add("full")
    return "full" if "full" in kinds else "bare" if kinds else None


def coverage(
    spec: dict[str, Any] | Spec,
    changed_files: list[Path | str],
    repo_root: Path | str | None = None,
) -> list[CoverageRow]:
    """Look for each criterion in the given files; files that are not test code are ignored."""
    if isinstance(spec, Spec):
        criteria, ref = spec.criteria, spec.ticket_id
    elif isinstance(spec, dict):
        raw = spec.get("acceptance_criteria", spec.get("criteria", []))
        ref = str(spec.get("ticket_id", ""))
        criteria = tuple(
            c if isinstance(c, Criterion) else Criterion(
                id=c["id"],
                description=c.get("description", ""),
                critical=c.get("critical", False),
            )
            for c in raw
        )
    else:
        criteria, ref = (), ""

    repo_path = Path(repo_root).resolve() if repo_root else None
    contents: list[tuple[str, list[str]]] = []
    for item in changed_files:
        path = Path(item)
        if not path.is_absolute() and repo_path:
            path = repo_path / path
        shown = path.as_posix()
        if repo_path:
            try:
                shown = path.resolve().relative_to(repo_path).as_posix()
            except ValueError:
                pass
        if not is_test_file(shown) or not path.is_file():
            continue
        try:
            contents.append((shown, path.read_text(encoding="utf-8", errors="replace").splitlines()))
        except OSError:
            continue

    rows: list[CoverageRow] = []
    for criterion in criteria:
        regex = _build_id_regex(criterion.id)
        bare: str | None = None
        full: str | None = None
        for shown, lines in contents:
            for lineno, line in enumerate(lines, start=1):
                kind = _best_match(regex, line, ref)
                if kind == "full":
                    full = f"{shown}:{lineno}"
                    break
                if kind == "bare" and bare is None:
                    bare = f"{shown}:{lineno}"
            if full:
                break
        evidence = full or bare
        rows.append(
            CoverageRow(
                ac_id=criterion.id,
                status="belegt" if evidence else "nicht belegt",
                evidence=evidence,
                description=criterion.description,
                critical=criterion.critical,
                qualified=full is not None,
            )
        )

    return rows


def coverage_findings(rows: list[CoverageRow]) -> list[dict[str, Any]]:
    """Produce report-v2 findings for uncovered critical acceptance criteria."""
    findings: list[dict[str, Any]] = []
    for row in rows:
        if row.critical and row.status == "nicht belegt":
            digest = hashlib.sha256(f"{row.ac_id}|{row.description}".encode("utf-8")).hexdigest()
            findings.append({
                "id": f"PS-AC-{digest[:12]}",
                "rule_id": "uncovered-critical-criterion",
                "category": "tests",
                "severity": "high",
                "confidence": 1.0,
                "status": "open",
                "title": f"Kritisches Akzeptanzkriterium {row.ac_id} nicht belegt",
                "file": "spec",
                "line": None,
                "evidence": f"Keine Testdatei nennt {row.ac_id}.",
                "explanation": f"Akzeptanzkriterium {row.ac_id} ist als kritisch markiert, aber kein Test verweist "
                               f"darauf: {row.description[:500]}",
            })
    return findings
