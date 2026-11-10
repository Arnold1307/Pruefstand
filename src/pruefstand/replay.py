"""Offline replay of recorded diffs against the local secret/diff scanner.

No GitLab, GitHub, or model calls. Cases live under a replay directory as
subfolders with one ``*.diff`` and ``expected.toml``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .diff_scan import scan_unified_diff
from .report import ReportError

_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_DIR = _ROOT / "eval" / "replay"
ENGINES = ("local", "agent")


def _load_expected(path: Path) -> dict[str, Any]:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected.toml must be a table")
    case_id = raw.get("case_id")
    file_path = raw.get("file")
    if not isinstance(case_id, str) or not case_id:
        raise ValueError(f"{path}: case_id must be a non-empty string")
    if not isinstance(file_path, str) or not file_path:
        raise ValueError(f"{path}: file must be a non-empty string")
    expected_no_finding = raw.get("expected_no_finding", False)
    if type(expected_no_finding) is not bool:
        raise ValueError(f"{path}: expected_no_finding must be a boolean")
    rule_id = raw.get("rule_id")
    if expected_no_finding:
        if rule_id is not None:
            raise ValueError(f"{path}: rule_id must be omitted when expected_no_finding is true")
    else:
        if not isinstance(rule_id, str) or not rule_id:
            raise ValueError(f"{path}: rule_id must be a non-empty string unless expected_no_finding")
    severity = raw.get("severity")
    if severity is not None and (not isinstance(severity, str) or not severity):
        raise ValueError(f"{path}: severity must be a non-empty string when set")
    return {
        "case_id": case_id,
        "file": file_path,
        "rule_id": rule_id,
        "expected_no_finding": expected_no_finding,
        "severity": severity,
    }


def discover_cases(replay_dir: Path) -> list[dict[str, Any]]:
    """Load cases from subfolders that contain expected.toml and exactly one *.diff."""
    root = replay_dir.resolve()
    if not root.is_dir():
        raise ValueError(f"replay directory does not exist: {root}")
    cases: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or child.name == "out":
            continue
        expected_path = child / "expected.toml"
        if not expected_path.is_file():
            continue
        diffs = sorted(child.glob("*.diff"))
        if len(diffs) != 1:
            raise ValueError(f"{child}: need exactly one *.diff, found {len(diffs)}")
        diff_path = diffs[0].resolve()
        if not diff_path.is_relative_to(root):
            raise ValueError(f"{child}: diff path escapes the replay directory")
        expected = _load_expected(expected_path)
        if expected["case_id"] in seen_ids:
            raise ValueError(f"duplicate case_id: {expected['case_id']}")
        seen_ids.add(expected["case_id"])
        cases.append({**expected, "diff_path": diff_path, "case_dir": child})
    if not cases:
        raise ValueError(f"no replay cases found under {root}")
    return cases


def _score_case(expected: dict[str, Any], findings: list[dict[str, Any]]) -> dict[str, Any]:
    file_path = expected["file"]
    on_file = [f for f in findings if f.get("file") == file_path]
    unexpected_critical = [
        f for f in findings
        if f.get("severity") == "critical"
        and not (
            not expected["expected_no_finding"]
            and f.get("file") == file_path
            and f.get("rule_id") == expected["rule_id"]
        )
    ]
    if expected["expected_no_finding"]:
        getroffen = len(on_file) == 0
        matched_rule = None
    else:
        match = next(
            (f for f in on_file if f.get("rule_id") == expected["rule_id"]),
            None,
        )
        if match is not None and expected.get("severity") is not None:
            if match.get("severity") != expected["severity"]:
                match = None
        getroffen = match is not None
        matched_rule = match.get("rule_id") if match else None
    return {
        "case_id": expected["case_id"],
        "getroffen": getroffen,
        "file": file_path,
        "expected_rule_id": expected["rule_id"],
        "expected_no_finding": expected["expected_no_finding"],
        "matched_rule_id": matched_rule,
        "actual_rule_ids": [f.get("rule_id") for f in findings],
        "unexpected_critical": bool(unexpected_critical),
    }


def run_local(replay_dir: Path) -> dict[str, Any]:
    """Scan each recorded diff locally and score against expected.toml."""
    cases = discover_cases(replay_dir)
    results = []
    true_positive = false_positive = false_negative = 0
    for case in cases:
        diff = case["diff_path"].read_text(encoding="utf-8")
        report = scan_unified_diff(
            diff,
            project=f"replay/{case['case_id']}",
            commit_sha="abcdef0123456789",
            rule_version="replay-1",
        )
        findings = report["findings"]
        scored = _score_case(case, findings)
        results.append(scored)
        if case["expected_no_finding"]:
            if scored["getroffen"]:
                true_positive += 1
            else:
                false_positive += len([f for f in findings if f.get("file") == case["file"]]) or 1
        else:
            if scored["getroffen"]:
                true_positive += 1
            else:
                false_negative += 1
            extras = [
                f for f in findings
                if not (f.get("file") == case["file"] and f.get("rule_id") == case["rule_id"])
            ]
            false_positive += len(extras)

    precision_den = true_positive + false_positive
    recall_den = true_positive + false_negative
    all_hit = all(item["getroffen"] for item in results)
    any_critical = any(item["unexpected_critical"] for item in results)
    return {
        "engine": "local",
        "replay_dir": str(replay_dir.resolve()),
        "case_count": len(results),
        "cases": results,
        "precision": (true_positive / precision_den) if precision_den else None,
        "recall": (true_positive / recall_den) if recall_den else None,
        "trefferquote": (sum(1 for item in results if item["getroffen"]) / len(results)) if results else None,
        "all_passed": all_hit and not any_critical,
        "unexpected_critical": any_critical,
    }


def write_report(result: dict[str, Any], replay_dir: Path) -> Path:
    """Write dated report and latest.json under eval/replay/out/."""
    out_dir = replay_dir.resolve() / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    dated = out_dir / f"{stamp}.json"
    latest = out_dir / "latest.json"
    payload = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    dated.write_text(payload, encoding="utf-8")
    latest.write_text(payload, encoding="utf-8")
    return dated


def _agent_not_approved() -> int:
    print("provider_not_approved", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline replay of recorded diffs against the local Prüfstand scanner.",
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=_DEFAULT_DIR,
        help="replay fixture directory (default: eval/replay)",
    )
    parser.add_argument(
        "--engine",
        choices=ENGINES,
        default="local",
        help="local = deterministic diff_scan; agent requires an approved provider key",
    )
    args = parser.parse_args(argv)

    if args.engine == "agent":
        # Without an approved provider key there is no HTTP and no model run (A-5 / AK-3).
        key = os.environ.get("PRUEFSTAND_LLM_API_KEY", "").strip()
        if not key:
            return _agent_not_approved()
        # Key alone is not provider approval; agent path remains opt-in (T4).
        return _agent_not_approved()

    try:
        result = run_local(args.dir)
        report_path = write_report(result, args.dir)
    except (OSError, UnicodeError, tomllib.TOMLDecodeError, ValueError, ReportError) as exc:
        print(f"pruefstand-replay: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"report: {report_path}", file=sys.stderr)
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
