"""Run the repository's small synthetic scanner smoke-evaluation corpus."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from .diff_scan import scan_unified_diff

_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_MANIFEST = _ROOT / "eval" / "manifest.json"


def _load_cases(manifest_path: Path) -> tuple[Path, list[dict[str, Any]]]:
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (
        not isinstance(raw, dict)
        or type(raw.get("schema_version")) is not int
        or raw.get("schema_version") != 1
        or not isinstance(raw.get("cases"), list)
    ):
        raise ValueError("manifest must contain schema_version 1 and a cases array")
    case_root = manifest_path.resolve().parent / "cases"
    cases = []
    names = set()
    for item in raw["cases"]:
        if not isinstance(item, dict) or set(item) != {"name", "diff", "expected_rule_ids"}:
            raise ValueError("each case needs exactly name, diff, and expected_rule_ids")
        if not isinstance(item["name"], str) or not item["name"] or item["name"] in names:
            raise ValueError("case names must be non-empty and unique")
        if not isinstance(item["diff"], str) or not isinstance(item["expected_rule_ids"], list) or not all(isinstance(rule, str) for rule in item["expected_rule_ids"]):
            raise ValueError(f"case {item['name']} has an invalid diff path or labels")
        diff_path = (case_root / item["diff"]).resolve()
        if not diff_path.is_relative_to(case_root.resolve()):
            raise ValueError(f"case {item['name']} diff path escapes the cases directory")
        names.add(item["name"])
        cases.append({**item, "path": diff_path})
    if not cases:
        raise ValueError("eval manifest has no cases")
    return case_root, cases


def evaluate(manifest_path: Path) -> dict[str, Any]:
    _, cases = _load_cases(manifest_path)
    true_positive = false_positive = false_negative = 0
    clean_negative_cases = false_positive_cases = 0
    details = []
    for case in cases:
        diff = case["path"].read_text(encoding="utf-8")
        report = scan_unified_diff(diff, project=f"eval/{case['name']}", commit_sha="abcdef012345", rule_version="smoke-1")
        expected = Counter(case["expected_rule_ids"])
        actual = Counter(finding["rule_id"] for finding in report["findings"])
        matched = expected & actual
        tp = sum(matched.values())
        fp = sum((actual - expected).values())
        fn = sum((expected - actual).values())
        true_positive += tp
        false_positive += fp
        false_negative += fn
        if not expected and not actual:
            clean_negative_cases += 1
        if not expected and actual:
            false_positive_cases += 1
        details.append({
            "case": case["name"],
            "expected_rule_ids": list(case["expected_rule_ids"]),
            "actual_rule_ids": [finding["rule_id"] for finding in report["findings"]],
            "pass": fp == 0 and fn == 0,
        })

    precision_denominator = true_positive + false_positive
    recall_denominator = true_positive + false_negative
    return {
        "manifest": str(manifest_path),
        "case_count": len(cases),
        "findings": {"true_positive": true_positive, "false_positive": false_positive, "false_negative": false_negative},
        "precision": true_positive / precision_denominator if precision_denominator else None,
        "recall": true_positive / recall_denominator if recall_denominator else None,
        "clean_negative_cases": clean_negative_cases,
        "false_positive_cases": false_positive_cases,
        "cases": details,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the small, synthetic Prüfstand scanner smoke eval.")
    parser.add_argument("--manifest", type=Path, default=_DEFAULT_MANIFEST, help="eval manifest JSON")
    args = parser.parse_args()
    try:
        result = evaluate(args.manifest)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"pruefstand-eval: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["findings"]["false_positive"] == 0 and result["findings"]["false_negative"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
