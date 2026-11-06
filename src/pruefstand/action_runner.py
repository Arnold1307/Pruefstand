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


def run_action(env: dict[str, str] | None = None) -> int:
    env_vars = os.environ if env is None else env

    command = env_vars.get("INPUT_COMMAND") or "review"
    diff_file = env_vars.get("INPUT_DIFF_FILE") or ""
    config_path = env_vars.get("INPUT_CONFIG_PATH") or ""
    sarif_output = env_vars.get("INPUT_SARIF_OUTPUT") or "pruefstand.sarif"
    report_output = env_vars.get("INPUT_REPORT_OUTPUT") or "pruefstand-report.json"
    change_doc_output = env_vars.get("INPUT_CHANGE_DOC_OUTPUT") or "pruefstand-change.md"
    spec_path = env_vars.get("INPUT_SPEC_PATH") or ""
    arch_path = env_vars.get("INPUT_ARCHITECTURE_PATH") or ""
    step_summary_flag = (env_vars.get("INPUT_STEP_SUMMARY") or "true").strip().lower() == "true"
    fail_on_findings = (env_vars.get("INPUT_FAIL_ON_FINDINGS") or "false").strip().lower() == "true"

    project = env_vars.get("GITHUB_REPOSITORY") or "local/repo"
    commit = env_vars.get("GITHUB_SHA") or "0000000000000000000000000000000000000000"
    base_ref = env_vars.get("GITHUB_BASE_REF") or ""
    step_summary_file = env_vars.get("GITHUB_STEP_SUMMARY") or ""
    github_output_file = env_vars.get("GITHUB_OUTPUT") or ""

    # 1. Obtain Diff
    diff_content = _get_diff(diff_file, base_ref)

    # 2. Run Deterministic Scan
    commit_sha = commit if re.fullmatch(r"[a-fA-F0-9]{7,64}", commit) else "0000000000000000000000000000000000000000"
    report = scan_unified_diff(diff_content, project=project, commit_sha=commit_sha, rule_version="prototype-1")

    # 3. Check Architecture rules if provided
    if arch_path and Path(arch_path).is_file():
        try:
            import tomllib
            with Path(arch_path).open("rb") as f:
                rules = tomllib.load(f)
            py_files = list(Path(".").glob("**/*.py"))
            arch_findings = check_architecture(py_files, rules)
            report.setdefault("findings", []).extend(arch_findings)
        except Exception as exc:
            sys.stderr.write(f"Notice: architecture check skipped or failed: {exc}\n")

    # 4. Check Spec Coverage if provided
    cov_rows = []
    if spec_path and Path(spec_path).is_file():
        try:
            spec_data = load_spec(Path(spec_path))
            changed_files = [Path(line[4:].strip()) for line in diff_content.splitlines() if line.startswith("+++ b/")]
            cov_rows = coverage(spec_data, changed_files, Path("."))
        except Exception as exc:
            sys.stderr.write(f"Notice: spec coverage check skipped or failed: {exc}\n")

    # 5. Evaluate Gate Policy
    policy = {
        "block_on_categories": ["security"],
        "block_on_severities": ["high"],
        "require_evidence": True,
    }
    gate_result = evaluate_gate(report.get("findings", []), policy)

    # 6. Save Reports
    sarif_dict = report_to_sarif(report)
    Path(sarif_output).write_text(json.dumps(sarif_dict, indent=2), encoding="utf-8")
    Path(report_output).write_text(json.dumps(report, indent=2), encoding="utf-8")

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
    Path(change_doc_output).write_text(change_doc_md, encoding="utf-8")

    # 8. Run Agent Command (review, describe, etc.) if requested
    agent_summary_md = ""
    try:
        from .agent import resolve_command, run_command
        from .ai_handler import build_handler
        settings_path = Path(config_path) if config_path and Path(config_path).is_file() else None
        settings = load_settings(settings_path)
        handler = build_handler(settings)
        mr = MergeRequest(
            project=project,
            commit_sha=commit,
            diff=diff_content,
            title=env_vars.get("GITHUB_EVENT_PULL_REQUEST_TITLE", ""),
        )
        cmd_resolved = resolve_command(command)
        tool_res = run_command(cmd_resolved, mr, settings, handler)
        agent_summary_md = tool_res.markdown
    except Exception as exc:
        agent_summary_md = f"<!-- Agent command notice: {exc} -->"

    # 9. Step Summary
    if step_summary_flag and step_summary_file:
        status_badge = "✅ **Gate Passed**" if gate_result.passed else "❌ **Gate Failed**"
        summary_sections = [
            f"## Prüfstand Code Review & Security Gate ({status_badge})\n",
            f"- **Findings:** {len(report.get('findings', []))}",
            f"- **Gate Policy:** {'Passed' if gate_result.passed else 'Failed'}",
        ]
        if gate_result.reasons:
            summary_sections.append(f"- **Gate Reasons:** {', '.join(gate_result.reasons)}")
        summary_sections.append("\n---\n")

        if agent_summary_md:
            summary_sections.append(f"### Review Summary\n\n{agent_summary_md}\n\n---\n")

        if change_doc_md:
            summary_sections.append(f"### Change Documentation\n\n{change_doc_md}\n")

        _write_step_summary(step_summary_file, "\n".join(summary_sections))

    # 10. GITHUB_OUTPUT
    outputs = {
        "sarif-path": str(Path(sarif_output).resolve()),
        "report-path": str(Path(report_output).resolve()),
        "change-doc-path": str(Path(change_doc_output).resolve()),
        "gate-passed": "true" if gate_result.passed else "false",
    }
    _write_github_output(github_output_file, outputs)

    if fail_on_findings and not gate_result.passed:
        sys.stderr.write("Prüfstand Gate Failure: Blocking findings encountered.\n")
        return 1

    return 0


def main() -> None:
    sys.exit(run_action())


if __name__ == "__main__":
    main()
