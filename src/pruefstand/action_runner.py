"""GitHub Action runner: entry point for GitHub Action composite runs.

Coordinates diff reading, deterministic scan, SARIF export, architecture check,
spec coverage, gate evaluation, change doc generation, and step summary output.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from pathlib import Path
from typing import Any, Mapping

from .arch_check import check_architecture
from .brain_review import (
    BrainReviewConfig,
    BrainReviewError,
    brain_reasons_to_findings,
    review_merge_request,
)
from .change_cli import ChangeInputs, build_document, mark_origin, parse_diff
from .change_doc import escape_markdown
from .config import load_settings
from .diff_scan import scan_unified_diff
from .gate_policy import evaluate_gate
from .git_providers import IntegrationError, LocalDiffProvider, LocalGitProvider, MergeRequest
from .release_evidence import add_entry, review_entry, write_reviews
from .report import ReportError, validate_report
from .sarif import report_to_sarif
from .spec import SpecError, load_spec, parse_spec_text
from .spec_coverage import CoverageRow, coverage, coverage_findings, find_test_files


class NotChecked(RuntimeError):
    """The change could not be checked. The run then fails instead of reporting zero findings."""


_FETCH_HINT = "Im Workflow bei actions/checkout `fetch-depth: 0` setzen, damit der Vergleichsstand vorhanden ist."


def _push_base(env: Mapping[str, str]) -> str:
    """The state before the push. A push can carry many commits; all of them are checked."""
    try:
        event = json.loads(Path(env.get("GITHUB_EVENT_PATH") or "").read_text(encoding="utf-8"))
        before, default_branch = event["before"], event["repository"]["default_branch"]
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", before) or not isinstance(default_branch, str):
            raise ValueError("unexpected event")
    except (OSError, ValueError, KeyError, TypeError):
        raise NotChecked("Das Push-Ereignis nennt keinen vorherigen Stand.") from None
    if before.strip("0"):
        return before
    # First push of a branch: new is what the default branch does not have.
    if env.get("GITHUB_REF_NAME") == default_branch:
        raise NotChecked("Erster Push des Standard-Branches: Es gibt keinen vorherigen Stand zum Vergleichen.")
    return f"origin/{default_branch}"


def _diff_base(env: Mapping[str, str]) -> str:
    if env.get("GITHUB_BASE_REF"):
        return f"origin/{env['GITHUB_BASE_REF']}"
    if env.get("GITHUB_EVENT_NAME") == "push" and not env.get("GITHUB_REF", "").startswith("refs/tags/"):
        return _push_base(env)
    return "HEAD~1"


def _target_branch_text(path: str, base_ref: str) -> tuple[str | None, str]:
    """Return (text, note) for a rule file. In a pull request the target branch decides, not the pull request.

    ``None`` means: read the file from the checkout. Paths are compared without following links, so a link
    in the pull request cannot make a repository file look like an outside one.
    """
    if not base_ref:
        return None, ""
    root = Path(os.path.abspath("."))
    try:
        name = Path(os.path.abspath(path)).relative_to(root).as_posix()
    except ValueError:
        return None, ""  # outside the checkout: provided by the workflow
    try:
        text = LocalGitProvider(root, base=f"origin/{base_ref}").read_base_file(name)
    except IntegrationError:
        raise ValueError(f"Stand im Ziel-Branch nicht lesbar. {_FETCH_HINT}") from None
    if text is None:
        return None, f"{_code(path)} ist nicht im Ziel-Branch; es gilt die Fassung aus dem Pull Request"
    try:
        same = Path(path).read_text(encoding="utf-8").splitlines() == text.splitlines()
    except (OSError, UnicodeError):
        same = False
    return text, "" if same else (
        f"der Pull Request ändert die Datei {_code(path)}; geprüft wurde gegen die Fassung im Ziel-Branch")


def _get_diff(diff_path: str, env: Mapping[str, str]) -> tuple[str, str]:
    """Return (diff, checked range). Never falls back to another range: that would check something else."""
    if diff_path:
        try:
            return LocalDiffProvider(Path(diff_path), project="local", commit_sha="0" * 40).get_merge_request().diff, \
                f"Diff-Datei {diff_path}"
        except (OSError, ValueError) as exc:
            raise NotChecked(f"Diff-Datei nicht lesbar ({type(exc).__name__}).") from None
    base = _diff_base(env)
    try:
        diff = LocalGitProvider(Path("."), base=base).get_merge_request().diff
    except IntegrationError:
        raise NotChecked(f"Kein Diff gegen `{base}` möglich. {_FETCH_HINT}") from None
    except ValueError as exc:
        raise NotChecked(f"Kein Diff gegen `{base}` möglich: {exc}") from None
    return diff, f"{base[:12] if re.fullmatch('[0-9a-f]{40,64}', base) else base}...HEAD"


def _stop_unchecked(reason: str, summary_file: str, output_file: str) -> int:
    _write_step_summary(summary_file, "\n".join([
        "## Prüfstand: ❌ Nicht geprüft", "",
        "Diese Änderung wurde **nicht** geprüft. Das ist kein bestandenes Gate.", "",
        f"- **Grund:** {reason}",
    ]))
    _write_github_output(output_file, {"gate-passed": "false"})
    sys.stderr.write(f"Prüfstand: nicht geprüft. {reason}\n")
    return 2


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


def _code(text: str) -> str:
    """Inline code for a table cell. Backslash escapes would be shown literally inside code."""
    return "`" + text.replace("`", "'").replace("|", "\\|").replace("\n", " ") + "`"


def _details(title: str, body: str) -> str:
    return f"<details><summary>{title}</summary>\n\n{body}\n\n</details>\n"


_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_MAX_LISTED = 10


def _summary_head(
    passed: bool, reasons: list[str], findings: list[dict[str, Any]], rows: list[CoverageRow],
    missing_critical: list[str], *, checked_range: str, files: int, additions: int, deletions: int,
    spec_given: bool, arch_given: bool, agent_error: str, rule_notes: list[str],
) -> list[str]:
    """Verdict first, then findings, then what was checked and what was not."""
    lines = [f"## Prüfstand: {'✅ Gate bestanden' if passed else '❌ Gate nicht bestanden'}", ""]
    lines += [f"- {escape_markdown(reason)}" for reason in reasons]
    if reasons:
        lines.append("")
    if findings:
        ordered = sorted(findings, key=lambda f: (_SEVERITY_ORDER[f["severity"]], f["file"], f["line"] or 0))
        lines += ["### 1 Befund" if len(findings) == 1 else f"### {len(findings)} Befunde", "", "| Schwere | Ort | Befund |", "| --- | --- | --- |"]
        for item in ordered[:_MAX_LISTED]:
            place = item["file"] + (f":{item['line']}" if item["line"] else "")
            lines.append(f"| {item['severity']} | {_code(place)} | {escape_markdown(item['title'])} |")
        if len(ordered) > _MAX_LISTED:
            lines.append(f"\n{len(ordered) - _MAX_LISTED} weitere im Bericht.")
        lines.append("")
    lines += ["### Umfang der Prüfung", "", "| Prüfung | Ergebnis |", "| --- | --- |",
              f"| Secret-Muster in neuen Zeilen | {files} Dateien (+{additions} / -{deletions}), "
              f"{_code(checked_range)} |"]
    if spec_given and rows:
        covered = sum(1 for row in rows if row.status == "belegt")
        gap = f", kritisch ohne Test: {escape_markdown(', '.join(missing_critical))}" if missing_critical else ""
        lines.append(f"| Kriterien mit Verweis in Tests | {covered} von {len(rows)}{gap} |")
    elif not spec_given:
        lines.append("| Kriterien mit Verweis in Tests | nicht geprüft, `spec-path` fehlt |")
    if not arch_given:
        lines.append("| Architekturregeln | nicht geprüft, `architecture-path` fehlt |")
    elif not any("Architekturregeln" in reason for reason in reasons):
        lines.append("| Architekturregeln (nur Python-Importe) | geprüft |")
    lines += [f"| Maßstab | {note} |" for note in rule_notes]
    if agent_error:
        lines.append(f"| Review-Befehl | {agent_error} |")
    lines += ["", "Ein bestandenes Gate heißt: keine blockierenden Befunde in diesem Umfang. "
              "Es ersetzt kein Review durch einen Menschen.", ""]
    return lines


def run_action(
    env: dict[str, str] | None = None,
    *,
    command: str | None = None,
    diff_file: str | None = None,
    config_path: str | None = None,
    sarif_output: str | None = None,
    report_output: str | None = None,
    change_doc_output: str | None = None,
    spec_path: str | None = None,
    architecture_path: str | None = None,
    step_summary: bool | None = None,
    fail_on_findings: bool | None = None,
    block_on_critical_criteria: bool | None = None,
    reviews_output: str | None = None,
) -> int:
    """Exit code 0: checked. 1: checked, gate failed. 2: not checked."""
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

    if block_on_critical_criteria is None:
        block_on_critical_criteria = (
            (env_vars.get("INPUT_BLOCK_ON_CRITICAL_CRITERIA") or "false").strip().lower() == "true")
    reviews_output_val = reviews_output or env_vars.get("INPUT_REVIEWS_OUTPUT") or ""

    project = env_vars.get("GITHUB_REPOSITORY") or "local/repo"
    commit = env_vars.get("GITHUB_SHA") or "0000000000000000000000000000000000000000"
    base_ref = env_vars.get("GITHUB_BASE_REF") or ""
    step_summary_file = env_vars.get("GITHUB_STEP_SUMMARY") or ""
    github_output_file = env_vars.get("GITHUB_OUTPUT") or ""

    # 1. Obtain Diff
    commit_sha = commit if re.fullmatch(r"[a-fA-F0-9]{7,64}", commit) else "0" * 40
    try:
        diff_content, checked_range = _get_diff(diff_file_val, env_vars)
        # 2. Run Deterministic Scan
        report = scan_unified_diff(diff_content, project=project, commit_sha=commit_sha, rule_version="prototype-1")
    except NotChecked as exc:
        return _stop_unchecked(str(exc), step_summary_file if step_summary_flag else "", github_output_file)
    except ValueError as exc:
        return _stop_unchecked(f"Der Diff ist nicht auswertbar: {exc}",
                               step_summary_file if step_summary_flag else "", github_output_file)
    changed_files, additions, deletions = parse_diff(diff_content)
    # Requested checks that could not run. They keep the gate from passing.
    not_checked: list[str] = []
    rule_notes: list[str] = []

    # 3. Check Architecture rules if provided
    if arch_path_val:
        try:
            text, note = _target_branch_text(arch_path_val, base_ref)
            rules = tomllib.loads(Path(arch_path_val).read_text(encoding="utf-8") if text is None else text)
            rule_notes += [note] if note else []
            report["findings"].extend(check_architecture([Path(name) for name in changed_files], rules, Path(".")))
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            not_checked.append(f"Architekturregeln `{arch_path_val}` nicht anwendbar ({type(exc).__name__}).")

    # 4. Check Spec Coverage if provided
    cov_rows: list[CoverageRow] = []
    spec_data = None
    if spec_path_val:
        try:
            text, note = _target_branch_text(spec_path_val, base_ref)
            spec_data = load_spec(Path(spec_path_val)) if text is None else parse_spec_text(text)
            rule_notes += [note] if note else []
            seen = set(changed_files)
            candidates = changed_files + [name for name in find_test_files(".") if name not in seen]
            cov_rows = coverage(spec_data, candidates, Path("."))
            report["findings"].extend(coverage_findings(cov_rows))
        except (SpecError, ValueError, OSError) as exc:
            not_checked.append(f"Anforderungsabgleich mit `{spec_path_val}` nicht möglich: {exc}")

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
    gate_result = evaluate_gate(report["findings"])
    missing_critical = [row.ac_id for row in cov_rows if row.critical and row.status == "nicht belegt"]
    gate_reasons = [*gate_result.reasons, *brain_gate_reasons, *not_checked]
    if block_on_critical_criteria and missing_critical:
        gate_reasons.append(f"Kritische Kriterien ohne Test: {', '.join(missing_critical)}")
    gate_passed = not gate_reasons and gate_result.passed and not brain_blocked
    try:
        report = validate_report(report)
    except ReportError as exc:
        return _stop_unchecked(f"Der Bericht verletzt den Vertrag: {exc}",
                               step_summary_file if step_summary_flag else "", github_output_file)

    # 6. Save Reports
    sarif_dict = report_to_sarif(report)
    for target in (sarif_output_val, report_output_val, change_doc_output_val):
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    Path(sarif_output_val).write_text(json.dumps(sarif_dict, indent=2), encoding="utf-8")
    Path(report_output_val).write_text(json.dumps(report, indent=2), encoding="utf-8")

    # 7. Render Change Documentation
    change_doc_md = build_document(
        ChangeInputs(changed_files=changed_files, additions=additions, deletions=deletions,
                     findings=report["findings"], notes=[*not_checked, "Abhängigkeitsdiagramm: in der Action nicht berechnet."]),
        mark_origin(cov_rows, changed_files),
    )
    Path(change_doc_output_val).write_text(change_doc_md, encoding="utf-8")

    # 7b. Review entry for ReleaseProof. Only a push knows the merge commit; a pull request does not.
    # No entry when a requested check did not run: the evidence would claim a review that is incomplete.
    if reviews_output_val and env_vars.get("GITHUB_EVENT_NAME") == "push" and not not_checked and not brain_blocked:
        write_reviews(Path(reviews_output_val), add_entry({}, commit.lower(), review_entry(report, cov_rows)))

    # 8. Run Agent Command (review, describe, etc.) if requested
    agent_summary_md = ""
    agent_error = ""
    try:
        if command_val != "scan":  # "scan" is the diff scan alone
            from .agent import run_command
            from .ai_handler import build_handler
            settings = load_settings(Path(config_path_val) if config_path_val else None)
            mr = MergeRequest(
                project=project,
                commit_sha=commit_sha,
                diff=diff_content,
                title=env_vars.get("GITHUB_EVENT_PULL_REQUEST_TITLE", ""),
            )
            agent_summary_md = run_command(
                command_val, mr, settings, build_handler(),
                options={"checklist": env_vars.get("PRUEFSTAND_COMPLIANCE_FILE") or None, "spec": spec_data},
            ).markdown
    except Exception as exc:
        agent_summary_md = ""
        agent_error = f"Befehl `{command_val}` nicht ausgeführt ({type(exc).__name__}). Der Diff-Scan ist davon unabhängig."

    # 9. Step Summary
    if step_summary_flag and step_summary_file:
        summary_sections = _summary_head(
            gate_passed, gate_reasons, report["findings"], cov_rows, missing_critical,
            checked_range=checked_range, files=len(changed_files), additions=additions, deletions=deletions,
            spec_given=bool(spec_path_val), arch_given=bool(arch_path_val), agent_error=agent_error,
            rule_notes=rule_notes,
        )

        if brain_result is not None:
            brain_status = "OK" if brain_result.get("ok") else "BLOCKED"
            checked = ", ".join(brain_result.get("checkedSpecs", [])) or "keine"
            summary_sections.append(
                f"### company-brain Merge-Request-Review ({brain_status})\n\n"
                f"- **Geprüfte Specs:** {checked}\n\n---\n"
            )

        if agent_summary_md:
            summary_sections.append(_details("Review im Detail", agent_summary_md))

        if change_doc_md:
            summary_sections.append(_details("Änderungsdokument", change_doc_md))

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
        sys.stderr.write("Prüfstand: Gate nicht bestanden.\n" + "".join(f"- {reason}\n" for reason in gate_reasons))
        return 1

    return 0


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(
        prog="pruefstand-action",
        description="Prüfstand GitHub Action Runner: execute review, diff scan, and SARIF export locally or in CI.",
    )
    parser.add_argument("--command", default=None, help="Action command: review, describe, improve, compliance, scan")
    parser.add_argument("--diff-file", default=None, help="Path to unified diff file")
    parser.add_argument("--config-path", default=None, help="Path to .pruefstand.toml")
    parser.add_argument("--sarif-output", default=None, help="Output path for SARIF 2.1.0")
    parser.add_argument("--report-output", default=None, help="Output path for JSON report")
    parser.add_argument("--change-doc-output", default=None, help="Output path for change doc markdown")
    parser.add_argument("--spec-path", default=None, help="Path to factory-spec.json")
    parser.add_argument("--architecture-path", default=None, help="Path to architecture.toml")
    parser.add_argument("--step-summary", action="store_true", default=None, help="Write summary to GITHUB_STEP_SUMMARY")
    parser.add_argument("--fail-on-findings", action="store_true", default=None, help="Exit with non-zero code on blocking findings")

    parser.add_argument("--block-on-critical-criteria", action="store_true", default=None,
                        help="Fail the gate when a critical criterion has no test")
    parser.add_argument("--reviews-output", default=None, help="Review entry for ReleaseProof (push runs only)")

    args = parser.parse_args(argv)

    exit_code = run_action(
        command=args.command,
        diff_file=args.diff_file,
        config_path=args.config_path,
        sarif_output=args.sarif_output,
        report_output=args.report_output,
        change_doc_output=args.change_doc_output,
        spec_path=args.spec_path,
        architecture_path=args.architecture_path,
        step_summary=args.step_summary,
        fail_on_findings=args.fail_on_findings,
        block_on_critical_criteria=args.block_on_critical_criteria,
        reviews_output=args.reviews_output,
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
