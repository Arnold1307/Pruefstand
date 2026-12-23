"""CLI that assembles the pull-request change document from the CI artifacts (Phase 5, Task 16).

The workflow used to hold this logic as inline Python. Keeping it here makes it testable
and keeps the YAML to a single call.

Usage:
    python -m pruefstand.change_cli --diff pr.diff --output change.md \
        [--scan scan.json] [--arch arch.json] [--spec base-spec.md]

Missing optional inputs (--scan, --arch, --spec) only reduce the report; they are named in
the document. Malformed required input exits with 2 and writes nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pruefstand.change_doc import render_change_doc
from pruefstand.spec import SpecError, load_spec
from pruefstand.spec_coverage import CoverageRow, coverage, find_test_files


class InputError(ValueError):
    """A required or present input file cannot be used."""


@dataclass
class ChangeInputs:
    changed_files: list[str]
    additions: int
    deletions: int
    findings: list[dict[str, Any]] = field(default_factory=list)
    edges_before: set[tuple[str, str]] = field(default_factory=set)
    edges_after: set[tuple[str, str]] = field(default_factory=set)
    unchecked: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def parse_diff(diff_text: str) -> tuple[list[str], int, int]:
    """Return (changed paths, additions, deletions) from a unified diff.

    Deleted files (``+++ /dev/null``) are not listed as changed paths.
    """
    files: list[str] = []
    additions = 0
    deletions = 0
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            target = line[4:].strip()
            if target.startswith("b/"):
                files.append(target[2:])
        elif line.startswith("+") and not line.startswith("+++"):
            additions += 1
        elif line.startswith("-") and not line.startswith("---"):
            deletions += 1
    return files, additions, deletions


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InputError(f"{path.name} unreadable: {type(exc).__name__}") from None


def load_scan_findings(path: Path | None) -> list[dict[str, Any]]:
    if path is None or not path.is_file():
        return []
    data = _read_json(path)
    findings = data.get("findings", []) if isinstance(data, dict) else []
    if not isinstance(findings, list):
        raise InputError(f"{path.name}: 'findings' is not a list")
    return [item for item in findings if isinstance(item, dict)]


def load_arch(path: Path | None, inputs: ChangeInputs) -> None:
    if path is None or not path.is_file():
        inputs.notes.append("Architekturcheck nicht ausgeführt (kein Ergebnis vorhanden).")
        return
    data = _read_json(path)
    if not isinstance(data, dict):
        raise InputError(f"{path.name}: expected a JSON object")
    inputs.findings.extend(f for f in data.get("findings", []) if isinstance(f, dict))
    inputs.edges_before = {tuple(edge) for edge in data.get("edges_before", [])}
    inputs.edges_after = {tuple(edge) for edge in data.get("edges_after", [])}
    inputs.unchecked = [str(item) for item in data.get("unchecked", [])]


def repo_test_files(tests_dir: Path) -> list[str]:
    """All test files below ``tests_dir``, as posix paths relative to the working directory."""
    if not tests_dir.is_dir():
        return []
    return [(tests_dir / name).as_posix() for name in find_test_files(tests_dir)]


def mark_origin(rows: list[CoverageRow], changed_files: list[str]) -> list[CoverageRow]:
    """Tell a reader whether the evidence sits in a file this PR touched or in existing tests."""
    changed = set(changed_files)
    marked: list[CoverageRow] = []
    for row in rows:
        if row.evidence is None:
            marked.append(row)
            continue
        path = row.evidence.rsplit(":", 1)[0]
        origin = "im PR geändert" if path in changed else "bestehender Test, nicht im PR geändert"
        if not row.qualified:
            origin += ", ohne Spec-Bezug"
        marked.append(replace(row, evidence=f"{row.evidence} ({origin})"))
    return marked


def load_coverage(
    spec_path: Path | None,
    changed_files: list[str],
    test_files: list[str],
    inputs: ChangeInputs,
) -> list[CoverageRow]:
    if spec_path is None or not spec_path.is_file():
        inputs.notes.append("Anforderungsabgleich nicht ausgeführt: kein Spec im Base-Branch.")
        return []
    try:
        spec = load_spec(spec_path)
    except (OSError, SpecError) as exc:
        # Visible in the document and in the job log; never a silent pass.
        inputs.notes.append(f"Anforderungsabgleich nicht ausgeführt: Spec ungültig ({type(exc).__name__}).")
        print(f"warning: spec check skipped: {type(exc).__name__}", file=sys.stderr)
        return []
    # Changed files first, so evidence from the PR is preferred over existing tests.
    candidates = list(changed_files) + [f for f in test_files if f not in set(changed_files)]
    return mark_origin(coverage(spec, candidates), changed_files)


def build_document(inputs: ChangeInputs, coverage_rows: list[CoverageRow]) -> str:
    stats = {
        "files": inputs.changed_files,
        "files_changed": len(inputs.changed_files),
        "additions": inputs.additions,
        "deletions": inputs.deletions,
    }
    document = render_change_doc(stats, inputs.edges_before, inputs.edges_after, coverage_rows, inputs.findings)
    extra: list[str] = []
    if inputs.unchecked:
        extra.append("## Nicht geprüfte Dateien")
        extra.append("")
        extra.extend(f"- `{path}`: nicht lesbar oder nicht parsebar" for path in inputs.unchecked)
        extra.append("")
    if inputs.notes:
        extra.append("## Hinweise")
        extra.append("")
        extra.extend(f"- {note}" for note in inputs.notes)
        extra.append("")
    return document + ("\n" + "\n".join(extra) if extra else "")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Assemble the PR change document")
    parser.add_argument("--diff", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--scan", type=Path, help="scan JSON with a 'findings' list")
    parser.add_argument("--arch", type=Path, help="output of pruefstand.arch_cli")
    parser.add_argument("--spec", type=Path, help="base-branch spec (Markdown or JSON)")
    parser.add_argument("--tests-dir", type=Path, default=Path("."),
                        help="directory searched for acceptance-criteria evidence")
    args = parser.parse_args(argv)

    try:
        diff_text = args.diff.read_text(encoding="utf-8", errors="replace")
        files, additions, deletions = parse_diff(diff_text)
        inputs = ChangeInputs(changed_files=files, additions=additions, deletions=deletions)
        inputs.findings.extend(load_scan_findings(args.scan))
        load_arch(args.arch, inputs)
        coverage_rows = load_coverage(args.spec, files, repo_test_files(args.tests_dir), inputs)
    except (OSError, UnicodeError) as exc:
        print(f"diff unreadable: {type(exc).__name__}", file=sys.stderr)
        return 2
    except InputError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    args.output.write_text(build_document(inputs, coverage_rows), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
