"""CLI for the architecture check and the import graph of changed Python files.

Usage:
    python -m pruefstand.arch_cli --rules architecture.toml \
        --base-root <dir with base tree> --head-root <dir with PR tree> \
        --files <list of changed repo-relative paths> --output arch.json

Writes JSON with ``findings`` (category ``architecture``), ``edges_before``,
``edges_after`` and ``unchecked`` (changed files that do not parse). Exit codes:
0 written, 2 unreadable input or rules. Findings alone do not change the exit code;
the gate policy decides what blocks.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path

from pruefstand.arch_check import check_architecture, import_edges, load_architecture_rules


def _read_changed(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip().endswith(".py")]


def build_report(rules: dict, base_root: Path, head_root: Path, changed: list[str]) -> dict:
    findings = check_architecture(changed, rules, repo_root=head_root)
    edges_after, unchecked = import_edges(head_root, changed)
    edges_before, _ = import_edges(base_root, changed)
    return {
        "findings": findings,
        "edges_before": sorted([list(edge) for edge in edges_before]),
        "edges_after": sorted([list(edge) for edge in edges_after]),
        "unchecked": sorted(set(unchecked)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Architecture check and import graph for changed files")
    parser.add_argument("--rules", required=True, type=Path)
    parser.add_argument("--base-root", required=True, type=Path)
    parser.add_argument("--head-root", required=True, type=Path)
    parser.add_argument("--files", required=True, type=Path, help="file with changed repo-relative paths")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        rules = load_architecture_rules(args.rules)
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        print(f"architecture rules unreadable: {type(exc).__name__}", file=sys.stderr)
        return 2
    try:
        changed = _read_changed(args.files)
    except (OSError, UnicodeError) as exc:
        print(f"changed-file list unreadable: {type(exc).__name__}", file=sys.stderr)
        return 2

    report = build_report(rules, args.base_root, args.head_root, changed)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"architecture: {len(report['findings'])} finding(s), "
        f"{len(report['edges_after'])} import edge(s), {len(report['unchecked'])} unchecked file(s)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
