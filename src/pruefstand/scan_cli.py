"""CLI entry point for local unified-diff scanning."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .diff_scan import scan_unified_diff
from .report import ReportError

MAX_DIFF_CHARS = 5_000_000


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan added unified-diff lines for common hard-coded secrets.")
    parser.add_argument("diff", type=Path, help="UTF-8 unified diff file")
    parser.add_argument("--project", required=True, help="repository/project identifier")
    parser.add_argument("--commit", required=True, help="commit SHA (7–64 hexadecimal characters)")
    parser.add_argument("--rules", default="prototype-1", help="rule-set version label")
    parser.add_argument("--output", type=Path, help="write JSON report to a file instead of stdout")
    parser.add_argument("--fail-on-findings", action="store_true", help="return exit code 1 when any finding exists")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-fA-F0-9]{7,64}", args.commit):
        parser.error("--commit must be a 7–64 character hexadecimal SHA")
    try:
        with args.diff.open("r", encoding="utf-8") as diff_file:
            diff = diff_file.read(MAX_DIFF_CHARS + 1)
        if len(diff) > MAX_DIFF_CHARS:
            raise ValueError(f"diff exceeds {MAX_DIFF_CHARS} characters")
        report = scan_unified_diff(diff, project=args.project, commit_sha=args.commit, rule_version=args.rules)
        output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.write_text(output, encoding="utf-8")
        else:
            sys.stdout.write(output)
    except (OSError, UnicodeError, ValueError, ReportError) as exc:
        print(f"pruefstand-scan: {exc}", file=sys.stderr)
        return 2
    return 1 if args.fail_on_findings and report["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
