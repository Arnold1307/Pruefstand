"""Generate candidate reports for one split of the shared regression corpus."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from .integrations import IntegrationError, run_configured_review
from .report import ReportError, validate_report
from .regression_manifest import validate_manifest

ENGINES = ("integrated", "agent")


def _agent_reviewer(config: Path | None, record: Path | None, replay: Path | None):
    """Build a review function that uses the agent's review tool, settings and prompts."""
    from .agent import run_command
    from .ai_handler import build_handler
    from .config import load_settings
    from .git_providers import MergeRequest

    settings = load_settings(config)
    handler = build_handler(record=record, replay=replay)

    def review(diff: str, *, project: str, commit_sha: str) -> dict:
        mr = MergeRequest(project=project, commit_sha=commit_sha, diff=diff)
        return run_command("review", mr, settings, handler).data["report"]

    return review


def run(manifest_path: Path, output_dir: Path, split: str, *, engine: str = "integrated",
        config: Path | None = None, record: Path | None = None, replay: Path | None = None) -> int:
    if engine not in ENGINES:
        raise ValueError(f"engine must be one of {', '.join(ENGINES)}")
    if engine == "integrated" and (config or record or replay):
        raise ValueError("--config, --record and --replay require --engine agent")
    manifest = validate_manifest(json.loads(manifest_path.read_text(encoding="utf-8")))
    root = (manifest_path.resolve().parent / "cases").resolve()
    reviewer = run_configured_review if engine == "integrated" else _agent_reviewer(config, record, replay)
    output_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for item in manifest["cases"]:
        if not isinstance(item, dict) or item.get("split") != split or item.get("adjudication") != "accepted":
            continue
        case_id = item.get("case_id")
        if not isinstance(case_id, str) or not re.fullmatch(r"CASE-[A-Za-z0-9-]{1,60}", case_id):
            raise ValueError("case_id has invalid format")
        diff_file = item.get("diff_file")
        if not isinstance(diff_file, str):
            raise ValueError(f"case {case_id} diff_file must be a string")
        path = (root / diff_file).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError(f"case {case_id} diff path is invalid")
        source = item.get("source", {})
        revision = source.get("revision") if isinstance(source, dict) else None
        sha = revision.lower() if isinstance(revision, str) and re.fullmatch(r"[a-fA-F0-9]{7,64}", revision) else hashlib.sha256(case_id.encode()).hexdigest()
        report = reviewer(path.read_text(encoding="utf-8"), project=f"eval/{case_id}", commit_sha=sha)
        report = validate_report(report)
        (output_dir / f"{case_id}.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        count += 1
    if count == 0:
        raise ValueError(f"no adjudicated cases found for split {split}")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the configured reviewer against one frozen dataset split.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--split", choices=("train", "validation", "test", "holdout"), default="holdout")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--engine", choices=ENGINES, default="integrated",
                        help="integrated (v0.3 path) or agent (review tool with TOML settings and prompts)")
    parser.add_argument("--config", type=Path, help="agent: TOML settings file to evaluate")
    record_group = parser.add_mutually_exclusive_group()
    record_group.add_argument("--record", type=Path, help="agent: append model responses to this JSONL file")
    record_group.add_argument("--replay", type=Path, help="agent: answer from a recording (offline)")
    args = parser.parse_args()
    try:
        count = run(args.manifest, args.output, args.split, engine=args.engine, config=args.config,
                    record=args.record, replay=args.replay)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, ReportError, IntegrationError) as exc:
        print(f"pruefstand-regression-run: {exc}", file=sys.stderr)
        return 2
    print(f"Generated {count} reports for split {args.split}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
