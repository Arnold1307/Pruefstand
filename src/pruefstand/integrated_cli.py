"""Fetch and review one MR using explicitly configured integrations."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .integrations import IntegrationError, fetch_configured_mr_context, run_configured_review


def main() -> int:
    parser = argparse.ArgumentParser(description="Read a configured GitLab MR and write a review report.")
    parser.add_argument("--output", type=Path, required=True, help="report JSON output path")
    args = parser.parse_args()
    try:
        mr = fetch_configured_mr_context()
        report = run_configured_review(
            mr["diff"],
            project=mr["project"],
            commit_sha=mr["commit_sha"],
            merge_request_iid=mr.get("merge_request_iid"),
            title=mr.get("title", ""),
            source_branch=mr.get("source_branch", ""),
            target_branch=mr.get("target_branch", ""),
        )
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (IntegrationError, OSError, ValueError) as exc:
        print(f"pruefstand-integrated: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
