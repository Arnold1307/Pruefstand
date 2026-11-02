"""CLI for validating a structured report without network or write access."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .report import ReportError, validate_report

MAX_REPORT_BYTES = 10_000_000


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Prüfstand JSON report (read-only).")
    parser.add_argument("report", type=Path, help="path to a UTF-8 report JSON file")
    args = parser.parse_args()
    try:
        if args.report.stat().st_size > MAX_REPORT_BYTES:
            raise ReportError(f"report file exceeds {MAX_REPORT_BYTES} bytes")
        report = json.loads(args.report.read_text(encoding="utf-8"))
        normalized = validate_report(report)
    except (OSError, UnicodeError, json.JSONDecodeError, ReportError) as exc:
        print(f"pruefstand: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(normalized, ensure_ascii=False, indent=2))
    print(f"Valid report: {len(normalized['findings'])} findings", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
