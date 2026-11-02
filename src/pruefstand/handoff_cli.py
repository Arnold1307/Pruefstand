"""Wrap a validated report in the versioned agent-handoff contract."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .report import ReportError, validate_report


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare a human-review-required agent handoff JSON artifact.")
    parser.add_argument("report", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--merge-request-iid")
    parser.add_argument("--task-id")
    args = parser.parse_args()
    try:
        report = validate_report(json.loads(args.report.read_text(encoding="utf-8")))
        if args.merge_request_iid and not re.fullmatch(r"[1-9][0-9]*", args.merge_request_iid):
            raise ValueError("merge request IID must be a positive integer")
        source = {"system": "pruefstand", "project": report["project"], "commit_sha": report["commit_sha"]}
        if args.merge_request_iid:
            source["merge_request_iid"] = args.merge_request_iid
        if args.task_id:
            source["task_id"] = args.task_id
        handoff = {"handoff_version": 1, "source": source, "report": report,
                   "delivery": {"status": "prepared", "human_review_required": True}}
        args.output.write_text(json.dumps(handoff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ReportError, ValueError) as exc:
        print(f"pruefstand-handoff: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
