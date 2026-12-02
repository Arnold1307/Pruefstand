"""GitHub Action runner: entry point for GitHub Action composite runs.

Coordinates diff reading, deterministic scan, SARIF export, architecture check,
spec coverage, gate evaluation, change doc generation, and step summary output.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from .arch_check import check_architecture
from .brain_review import (
    BrainReviewConfig,
    BrainReviewError,
    brain_reasons_to_findings,
    review_merge_request,
)
from .change_doc import render_change_doc
from .config import load_settings
from .diff_scan import scan_unified_diff
from .gate_policy import evaluate_gate
from .git_providers import MergeRequest
from .sarif import report_to_sarif
from .spec import load_spec
from .spec_coverage import coverage


def _get_diff(diff_path_str: str | None, base_ref: str | None) -> str:
    if diff_path_str and Path(diff_path_str).is_file():
        return Path(diff_path_str).read_text(encoding="utf-8", errors="replace")

    # Try local git diff
    if base_ref:
        cmd = ["git", "diff", f"origin/{base_ref}...HEAD"]
    else:
        cmd = ["git", "diff", "HEAD~1...HEAD"]

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode == 0 and res.stdout:
            return res.stdout
    except Exception:
        pass

    # Fallback git diff HEAD
    try:
        res = subprocess.run(["git", "diff", "HEAD"], capture_output=True, text=True, check=False)
        if res.returncode == 0 and res.stdout:
            return res.stdout
    except Exception:
        pass

    return ""


def _write_github_output(output_path: str, key_values: dict[str, str]) -> None:
    if not output_path:
        return
    try:
        path = Path(output_path)
        with path.open("a", encoding="utf-8") as handle:
            for k, v in key_values.items():
                handle.write(f"{k}={v}\n")
    except Exception as exc:
        sys.stderr.write(f"Warning: could not write to GITHUB_OUTPUT: {exc}\n")


def _write_step_summary(summary_path: str, content: str) -> None:
    if not summary_path:
        return
    try:
        path = Path(summary_path)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(content)
            handle.write("\n\n")
    except Exception as exc:
        sys.stderr.write(f"Warning: could not write to GITHUB_STEP_SUMMARY: {exc}\n")


def run_action(
    env: dict[str, str] | None = None,
    *,
    command: str | None = None,
    github_token: str | None = None,
    diff_file: str | None = None,
    config_path: str | None = None,
    sarif_output: str | None = None,
    report_output: str | None = None,
    change_doc_output: str | None = None,
    spec_path: str | None = None,
    architecture_path: str | None = None,
    step_summary: bool | None = None,
    fail_on_findings: bool | None = None,
) -> int:
    env_vars = os.environ if env is None else env

    command_val = command or env_vars.get("INPUT_COMMAND") or "review"
    diff_file_val = diff_file or env_vars.get("INPUT_DIFF_FILE") or ""
    config_path_val = config_path or env_vars.get("INPUT_CONFIG_PATH") or ""
    sarif_output_val = sarif_output or env_vars.get("INPUT_SARIF_OUTPUT") or "pruefstand.sarif"
    report_output_val = report_output or env_vars.get("INPUT_REPORT_OUTPUT") or "pruefstand-report.json"
    change_doc_output_val = change_doc_output or env_vars.get("INPUT_CHANGE_DOC_OUTPUT") or "pruefstand-change.md"
    spec_path_val = spec_path or env_vars.get("INPUT_SPEC_PATH") or ""
    arch_path_val = architecture_path or env_vars.get("INPUT_ARCHITECTURE_PATH") or ""
    if step_summary is not None:
        step_summary_flag = step_summary
    else:
        step_summary_flag = (env_vars.get("INPUT_STEP_SUMMARY") or "true").strip().lower() == "true"
    if fail_on_findings is not None:
        fail_flag = fail_on_findings
    else:
        fail_flag = (env_vars.get("INPUT_FAIL_ON_FINDINGS") or "false").strip().lower() == "true"

    project = env_vars.get("GITHUB_REPOSITORY") or "local/repo"
    commit = env_vars.get("GITHUB_SHA") or "0000000000000000000000000000000000000000"
    base_ref = env_vars.get("GITHUB_BASE_REF") or ""
    step_summary_file = env_vars.get("GITHUB_STEP_SUMMARY") or ""
    github_output_file = env_vars.get("GITHUB_OUTPUT") or ""

    # 1. Obtain Diff
    diff_content = _get_diff(diff_file_val, base_ref)

    # 2. Run Deterministic Scan
    commit_sha = commit if re.fullmatch(r"[a-fA-F0-9]{7,64}", commit) else "0000000000000000000000000000000000000000"
    report = scan_unified_diff(diff_content, project=project, commit_sha=commit_sha, rule_version="prototype-1")

    # 3. Check Architecture rules if provided
    if arch_path_val and Path(arch_path_val).is_file():
        try:
            import tomllib
            with Path(arch_path_val).open("rb") as f:
                rules = tomllib.load(f)
            py_files = list(Path(".").glob("**/*.py"))
            arch_findings = check_architecture(py_files, rules)
            report.setdefault("findings", []).extend(arch_findings)
        except Exception as exc:
            sys.stderr.write(f"Notice: architecture check skipped or failed: {exc}\n")

    # 4. Check Spec Coverage if provided
    cov_rows = []
    if spec_path_val and Path(spec_path_val).is_file():
        try:
            spec_data = load_spec(Path(spec_path_val))
            changed_files = [Path(line[4:].strip()) for line in diff_content.splitlines() if line.startswith("+++ b/")]
            cov_rows = coverage(spec_data, changed_files, Path("."))
        except Exception as exc:
            sys.stderr.write(f"Notice: spec coverage check skipped or failed: {exc}\n")

    # 4b. Optional company-brain Merge-Request Review (fail-closed when configured)
    brain_result: dict[str, Any] | None = None
    brain_blocked = False
    brain_gate_reasons: list[str] = []
    try:
        brain_cfg = BrainReviewConfig.from_env(env_vars)
    except BrainReviewError as exc:
        brain_cfg = None
        brain_blocked = True
        err_result = {
            "ok": False,
            "reasons": [{"code": "BRAIN_CONFIG_INVALID", "summary": str(exc), "specPath": "", "quote": ""}],
            "checkedSpecs": [],
        }
        brain_result = err_result
        report.setdefault("findings", []).extend(brain_reasons_to_findings(err_result))
        brain_gate_reasons.append(f"company-brain: {exc}")

    if brain_cfg is not None:
        raw_iid = (env_vars.get("GITHUB_PR_NUMBER") or env_vars.get("PRUEFSTAND_GITLAB_MR_IID") or "").strip()
        if not raw_iid:
            ref_match = re.match(r"^refs/pull/(\d+)/", env_vars.get("GITHUB_REF", ""))
            raw_iid = ref_match.group(1) if ref_match else ""
        mr_iid = int(raw_iid) if raw_iid.isdigit() else None
        spec_refs = [s.strip() for s in env_vars.get("COMPANY_BRAIN_SPEC_REFS", "").split(",") if s.strip()]
        brain_result = review_merge_request(
            brain_cfg,
            project=project,
            diff=diff_content,
            merge_request_iid=mr_iid,
            title=env_vars.get("GITHUB_EVENT_PULL_REQUEST_TITLE", ""),
            source_branch=env_vars.get("GITHUB_HEAD_REF", ""),
            target_branch=base_ref,
            spec_refs=spec_refs,
        )
        if brain_result.get("ok") is not True:
            brain_blocked = True
            report.setdefault("findings", []).extend(brain_reasons_to_findings(brain_result))
            for reason in brain_result.get("reasons", []):
                code = str(reason.get("code") or "REVIEW_BLOCKED")
                summary = str(reason.get("summary") or "Blocked by company-brain")
                brain_gate_reasons.append(f"company-brain {code}: {summary}")

    # 5. Evaluate Gate Policy
    policy = {
        "block_on_categories": ["security"],
        "block_on_severities": ["high"],
        "require_evidence": True,
    }
    gate_result = evaluate_gate(report.get("findings", []), policy)
    gate_passed = gate_result.passed and not brain_blocked
    gate_reasons = [*gate_result.reasons, *brain_gate_reasons]

    # 6. Save Reports
    sarif_dict = report_to_sarif(report)
    Path(sarif_output_val).write_text(json.dumps(sarif_dict, indent=2), encoding="utf-8")
    Path(report_output_val).write_text(json.dumps(report, indent=2), encoding="utf-8")

    # 7. Render Change Documentation
    diff_stats = {
        "files_changed": diff_content.count("diff --git") or (1 if diff_content.strip() else 0),
        "additions": sum(1 for line in diff_content.splitlines() if line.startswith("+") and not line.startswith("+++")),
        "deletions": sum(1 for line in diff_content.splitlines() if line.startswith("-") and not line.startswith("---")),
    }
    change_doc_md = render_change_doc(
        diff_stats,
        import_edges_before=set(),
        import_edges_after=set(),
        coverage=cov_rows,
        findings=report.get("findings", []),
    )
    Path(change_doc_output_val).write_text(change_doc_md, encoding="utf-8")

    # 8. Run Agent Command (review, describe, etc.) if requested
    agent_summary_md = ""
    try:
        from .agent import resolve_command, run_command
        from .ai_handler import build_handler
        settings_path = Path(config_path_val) if config_path_val and Path(config_path_val).is_file() else None
        settings = load_settings(settings_path)
        handler = build_handler(settings)
        mr = MergeRequest(
            project=project,
            commit_sha=commit,
            diff=diff_content,
            title=env_vars.get("GITHUB_EVENT_PULL_REQUEST_TITLE", ""),
        )
        cmd_resolved = resolve_command(command_val)
        tool_res = run_command(cmd_resolved, mr, settings, handler)
        agent_summary_md = tool_res.markdown
    except Exception as exc:
        agent_summary_md = f"<!-- Agent command notice: {exc} -->"

    # 9. Step Summary
    if step_summary_flag and step_summary_file:
        status_badge = "✅ **Gate Passed**" if gate_passed else "❌ **Gate Failed**"
        summary_sections = [
            f"## Prüfstand Code Review & Security Gate ({status_badge})\n",
            f"- **Findings:** {len(report.get('findings', []))}",
            f"- **Gate Policy:** {'Passed' if gate_passed else 'Failed'}",
        ]
        if gate_reasons:
            summary_sections.append(f"- **Gate Reasons:** {', '.join(gate_reasons)}")
        summary_sections.append("\n---\n")

        if brain_result is not None:
            brain_status = "OK" if brain_result.get("ok") else "BLOCKED"
            checked = ", ".join(brain_result.get("checkedSpecs", [])) or "keine"
            summary_sections.append(
                f"### company-brain Merge-Request-Review ({brain_status})\n\n"
                f"- **Geprüfte Specs:** {checked}\n\n---\n"
            )

        if agent_summary_md:
            summary_sections.append(f"### Review Summary\n\n{agent_summary_md}\n\n---\n")

        if change_doc_md:
            summary_sections.append(f"### Change Documentation\n\n{change_doc_md}\n")

        _write_step_summary(step_summary_file, "\n".join(summary_sections))

    # 10. GITHUB_OUTPUT
    outputs = {
        "sarif-path": str(Path(sarif_output_val).resolve()),
        "report-path": str(Path(report_output_val).resolve()),
        "change-doc-path": str(Path(change_doc_output_val).resolve()),
        "gate-passed": "true" if gate_passed else "false",
    }
    _write_github_output(github_output_file, outputs)

    if brain_blocked or (fail_flag and not gate_passed):
        sys.stderr.write("Prüfstand Gate Failure: Blocking findings encountered.\n")
        return 1

    return 0


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(
        prog="pruefstand-action",
        description="Prüfstand GitHub Action Runner: execute review, diff scan, and SARIF export locally or in CI.",
    )
    parser.add_argument("--command", default=None, help="Action command: review, describe, improve, compliance, scan")
    parser.add_argument("--github-token", default=None, help="GitHub token for PR diff fetching")
    parser.add_argument("--diff-file", default=None, help="Path to unified diff file")
    parser.add_argument("--config-path", default=None, help="Path to .pruefstand.toml")
    parser.add_argument("--sarif-output", default=None, help="Output path for SARIF 2.1.0")
    parser.add_argument("--report-output", default=None, help="Output path for JSON report")
    parser.add_argument("--change-doc-output", default=None, help="Output path for change doc markdown")
    parser.add_argument("--spec-path", default=None, help="Path to factory-spec.json")
    parser.add_argument("--architecture-path", default=None, help="Path to architecture.toml")
    parser.add_argument("--step-summary", action="store_true", default=None, help="Write summary to GITHUB_STEP_SUMMARY")
    parser.add_argument("--fail-on-findings", action="store_true", default=None, help="Exit with non-zero code on blocking findings")

    args = parser.parse_args(argv)

    exit_code = run_action(
        command=args.command,
        github_token=args.github_token,
        diff_file=args.diff_file,
        config_path=args.config_path,
        sarif_output=args.sarif_output,
        report_output=args.report_output,
        change_doc_output=args.change_doc_output,
        spec_path=args.spec_path,
        architecture_path=args.architecture_path,
        step_summary=args.step_summary,
        fail_on_findings=args.fail_on_findings,
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
