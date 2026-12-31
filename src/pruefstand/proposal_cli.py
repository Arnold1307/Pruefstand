"""Draft team-rule proposals from recurring, already validated findings."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from .report import ReportError, validate_report


def _report_from_file(data: object) -> object:
    """Accept a bare schema-v2 report or the agent's JSON envelope (``--format json``), which wraps it."""
    if isinstance(data, dict) and "report" in data and "tool" in data:
        return data["report"]
    return data


def draft_proposals(report_paths: list[Path], *, minimum_projects: int = 3) -> list[dict]:
    occurrences: dict[str, dict[tuple[str, str], dict]] = defaultdict(dict)
    for path in report_paths:
        report = validate_report(_report_from_file(json.loads(path.read_text(encoding="utf-8"))))
        for finding in report["findings"]:
            key = finding["rule_id"]
            project_commit = (report["project"], report["commit_sha"])
            occurrences[key][project_commit] = {
                "project": report["project"], "commit_sha": report["commit_sha"],
                "finding_id": finding["id"], "title": finding["title"],
                "category": finding["category"], "severity": finding["severity"],
            }
    proposals = []
    for rule_id, seen in sorted(occurrences.items()):
        projects = sorted({project for project, _ in seen})
        if len(projects) < minimum_projects:
            continue
        examples = list(seen.values())[:50]
        proposals.append({
            "proposal_version": 1,
            "status": "draft",
            "requires_human_approval": True,
            "target": "company-skill-path",
            "rule_id": rule_id,
            "title": f"Review recurring finding pattern: {examples[0]['title']}",
            "summary": f"Finding rule {rule_id} recurred across {len(projects)} projects. Review whether a team rule or reusable skill would prevent it.",
            "occurrence_count": len(seen),
            "distinct_project_count": len(projects),
            "examples": examples,
        })
    return proposals


def main() -> int:
    parser = argparse.ArgumentParser(description="Draft, but do not publish, recurring team-rule proposals.")
    parser.add_argument("reports", nargs="+", type=Path)
    parser.add_argument("--minimum-projects", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.minimum_projects < 2:
            raise ValueError("minimum-projects must be at least 2")
        proposals = draft_proposals(args.reports, minimum_projects=args.minimum_projects)
        args.output.write_text(json.dumps({"schema_version": 1, "proposals": proposals},
                                          ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, UnicodeError, json.JSONDecodeError, ReportError, ValueError) as exc:
        print(f"pruefstand-proposals: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
