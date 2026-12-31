"""Review-Berichte für den Release-Nachweis bereitstellen (``releaseproof release --reviews``).

ReleaseProof ordnet jedem Merge einen Review-Bericht zu. Dieses Modul schreibt dafür je Merge-Commit einen
Eintrag nach ``sdlc-evidence/v1`` (``review_report``): Prüfsumme, Anzahl der Befunde, Kriterien. Befundtexte
und Quellcode stehen nicht darin.

    pruefstand-release-evidence add --report pruefstand-report.json --merge-commit <SHA> --reviews reviews.json
    pruefstand-release-evidence collect --output reviews.json artefakte/*/reviews.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

from .events import report_sha256
from .report import ReportError, validate_report
from .spec import SpecError, load_spec
from .spec_coverage import CoverageRow, coverage, find_test_files

_FULL_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_CRITERION = re.compile(r"AK-[0-9]+")
_SEVERITIES = ("critical", "high", "medium", "low")


class EvidenceError(ValueError):
    """The review entry cannot be written without weakening the evidence."""


def review_entry(report: Mapping[str, Any], rows: Sequence[CoverageRow] = ()) -> dict[str, Any]:
    """One ``review_report``. Only ``SPEC-21#AK-1`` counts as covered; a bare ``AK-1`` could mean any spec.

    The contract has no field for ``info`` findings; they are part of the hash only.
    """
    return {
        "hash": f"sha256:{report_sha256(report)}",
        "findings": {level: sum(1 for f in report["findings"] if f["severity"] == level) for level in _SEVERITIES},
        "criterion_coverage": [
            {"criterion_id": row.ac_id, "status": "covered" if row.qualified else "not_covered"}
            for row in rows if _CRITERION.fullmatch(row.ac_id)
        ],
    }


def add_entry(reviews: Mapping[str, Any], merge_commit: str, entry: Mapping[str, Any]) -> dict[str, Any]:
    """Return ``reviews`` plus the entry. An existing, different entry is an error, never overwritten."""
    if not _FULL_SHA.fullmatch(merge_commit):
        raise EvidenceError("merge commit must be a full lowercase SHA (40 or 64 characters)")
    if merge_commit in reviews and reviews[merge_commit] != entry:
        raise EvidenceError(f"{merge_commit[:12]} already has a different review report")
    return {**reviews, merge_commit: dict(entry)}


def _read_reviews(path: Path) -> dict[str, Any]:
    data = _read_json(path)
    if not isinstance(data, dict) or not all(
            _FULL_SHA.fullmatch(key) and isinstance(value, dict) and set(value) == {
                "hash", "findings", "criterion_coverage"} for key, value in data.items()):
        raise EvidenceError(f"{path.name} is not a reviews file")
    return data


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"{path.name} unreadable: {type(exc).__name__}") from None


def write_reviews(path: Path, reviews: Mapping[str, Any]) -> None:
    """Write via a temporary file, so an aborted run leaves the previous evidence intact."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(reviews, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _add(args: argparse.Namespace) -> int:
    report = validate_report(_read_json(args.report))
    rows: list[CoverageRow] = []
    if args.spec:
        rows = coverage(load_spec(args.spec), find_test_files(args.repo), args.repo)
    if not args.merge_commit.startswith(report["commit_sha"]):
        print(f"Hinweis: Der Bericht prüfte einen anderen Commit ({report['commit_sha'][:12]}) als den Merge. "
              "Nur verwenden, wenn beide denselben Inhalt haben.", file=sys.stderr)
    existing = _read_reviews(args.reviews) if args.reviews.exists() else {}
    write_reviews(args.reviews, add_entry(existing, args.merge_commit, review_entry(report, rows)))
    return 0


def _collect(args: argparse.Namespace) -> int:
    merged: dict[str, Any] = {}
    for path in args.inputs:
        for commit, entry in _read_reviews(path).items():
            merged = add_entry(merged, commit, entry)
    write_reviews(args.output, merged)
    print(f"{len(merged)} Review-Berichte in {args.output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pruefstand-release-evidence", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="Bericht einem Merge-Commit zuordnen")
    add.add_argument("--report", required=True, type=Path)
    add.add_argument("--merge-commit", required=True, help="voller SHA des Merge-Commits")
    add.add_argument("--reviews", required=True, type=Path, help="Zieldatei; wird ergänzt")
    add.add_argument("--spec", type=Path, help="factory-spec/v1 für die Kriterien-Abdeckung")
    add.add_argument("--repo", type=Path, default=Path("."), help="Checkout für die Testsuche")
    add.set_defaults(run=_add)
    collect = commands.add_parser("collect", help="mehrere reviews.json zusammenführen")
    collect.add_argument("--output", required=True, type=Path)
    collect.add_argument("inputs", nargs="+", type=Path)
    collect.set_defaults(run=_collect)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (EvidenceError, ReportError, SpecError, ValueError, OSError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
