"""PR-Agent-style CLI: ``pruefstand-agent --mr_url <URL> review``.

Commands: review, describe, improve, ask "<Frage>", update_changelog, help. Settings can be changed
with ``--section.key=value`` (e.g. ``--pr_reviewer.num_max_findings=3``).
Results are written to stdout or ``--output``; nothing is posted to GitLab.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .agent import COMMANDS, help_text, resolve_command, run_command
from .ai_handler import build_handler
from .config import ConfigError, default_config_path, load_settings, parse_overrides
from .git_providers import (
    GitHubProvider,
    GitLabProvider,
    GitProvider,
    LocalDiffProvider,
    LocalGitProvider,
)
from .integrations import IntegrationError
from .report import ReportError
from .spec import SpecError, load_spec

MAX_DESCRIPTION_BYTES = 20_000


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pruefstand-agent",
        description="Read-only MR review agent (review, describe, improve, ask, update_changelog, compliance).",
        epilog="Settings: --section.key=value, e.g. --pr_reviewer.num_max_findings=3")
    parser.add_argument("--source", choices=("gitlab", "github", "diff", "local"),
                        help="explicit source provider (default: inferred from other options)")
    parser.add_argument("--github-repo", help="GitHub repository in owner/repo format")
    parser.add_argument("--github-pr", type=int, help="GitHub pull request number")
    parser.add_argument("--github-api-url", default="https://api.github.com",
                        help="GitHub API base URL (default: https://api.github.com)")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--mr_url", help="GitLab MR URL below PRUEFSTAND_GITLAB_URL")
    source.add_argument("--diff", type=Path, help="local unified diff file instead of GitLab")
    source.add_argument("--local", action="store_true",
                        help="local git checkout: review <base>...HEAD of --repo")
    parser.add_argument("--repo", type=Path, default=Path("."), help="git checkout for --local (default: .)")
    parser.add_argument("--base", default="main", help="base ref for --local (default: main)")
    parser.add_argument("--record", type=Path, help="append model responses (no prompts) to this JSONL file")
    parser.add_argument("--replay", type=Path, help="answer from a recording instead of a live model")
    parser.add_argument("--checklist", type=Path, help="compliance: TOML checklist (or PRUEFSTAND_COMPLIANCE_FILE)")
    parser.add_argument("--spec", type=Path, help="factory-spec/v1 JSON: acceptance criteria for review")
    parser.add_argument("--project", help="project identifier (with --diff; optional with --local)")
    parser.add_argument("--commit", help="commit SHA (with --diff)")
    parser.add_argument("--title", default="", help="MR title (with --diff)")
    parser.add_argument("--description-file", type=Path, help="MR description file (with --diff)")
    parser.add_argument("--config", type=Path, help="TOML settings file (default: ./.pruefstand.toml)")
    parser.add_argument("--output", type=Path, help="write result to this file instead of stdout")
    parser.add_argument("--format", choices=("markdown", "json"), help="override config.output_format")
    parser.add_argument("--fail-on-findings", action="store_true",
                        help="review/compliance: exit code 1 when the report contains findings")
    parser.add_argument("command", help=f"one of: {', '.join([*COMMANDS, 'help'])}")
    parser.add_argument("args", nargs="*", help="command arguments, e.g. the question for ask")
    return parser


def _provider(args: argparse.Namespace, parser: argparse.ArgumentParser) -> GitProvider:
    if args.source == "github":
        if args.github_repo and args.github_pr:
            return GitHubProvider(getattr(args, "github_api_url", "https://api.github.com"),
                                  args.github_repo, args.github_pr)
        return GitHubProvider.from_env()
    if args.diff or args.source == "diff":
        if not args.project or not args.commit:
            parser.error("--diff requires --project and --commit")
        description = ""
        if args.description_file:
            raw = args.description_file.read_bytes()[:MAX_DESCRIPTION_BYTES]
            description = raw.decode("utf-8", errors="replace")
        return LocalDiffProvider(args.diff, project=args.project, commit_sha=args.commit,
                                 title=args.title, description=description)
    if args.local or args.source == "local":
        return LocalGitProvider(args.repo, base=args.base, project=args.project or "")
    if args.mr_url:
        if "github.com" in args.mr_url or "/pull/" in args.mr_url:
            return GitHubProvider.from_url(args.mr_url)
        return GitLabProvider.from_url(args.mr_url)
    if args.github_repo and args.github_pr:
        return GitHubProvider(getattr(args, "github_api_url", "https://api.github.com"),
                              args.github_repo, args.github_pr)
    return GitLabProvider.from_env()


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args, extra = parser.parse_known_args(argv)
    try:
        command = resolve_command(args.command)
        if command == "help":
            sys.stdout.write(help_text())
            return 0
        settings = load_settings(args.config or default_config_path(), parse_overrides(extra))
        output_format = args.format or settings.get("config", "output_format")
        mr = _provider(args, parser).get_merge_request()
        checklist = args.checklist or os.getenv("PRUEFSTAND_COMPLIANCE_FILE") or None
        spec = load_spec(args.spec) if args.spec else None
        result = run_command(command, mr, settings, build_handler(record=args.record, replay=args.replay),
                             args=args.args,
                             options={"checklist": checklist, "spec": spec})
        text = (json.dumps(result.as_json(), ensure_ascii=False, indent=2) + "\n"
                if output_format == "json" else result.markdown)
        if args.output:
            args.output.write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
    except (ConfigError, IntegrationError, ReportError, SpecError, OSError, UnicodeError, ValueError) as exc:
        print(f"pruefstand-agent: {exc}", file=sys.stderr)
        return 2
    if args.fail_on_findings and command in {"review", "compliance"} and result.data["report"]["findings"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
