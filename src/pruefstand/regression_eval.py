"""Score candidate reports against a frozen, repository-separated label set."""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .report import CATEGORIES, SEVERITIES, ReportError, validate_report
from .regression_manifest import validate_manifest


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _wilson(successes: int, total: int) -> list[float] | None:
    if total == 0:
        return None
    z = 1.959963984540054
    p = successes / total
    d = 1 + z * z / total
    center = (p + z * z / (2 * total)) / d
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / d
    return [max(0.0, center - margin), min(1.0, center + margin)]


def _matches(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    if any(expected.get(key) != actual.get(key) for key in ("file", "rule_id", "category", "severity")):
        return False
    line = actual.get("line")
    interval = expected.get("line_range")
    return isinstance(line, int) and isinstance(interval, list) and interval[0] <= line <= interval[1]


def evaluate(manifest_path: Path, predictions_dir: Path, *,
             run_metadata: dict[str, str] | None = None, split_filter: str = "holdout") -> dict[str, Any]:
    manifest = validate_manifest(_load(manifest_path))
    case_root = (manifest_path.resolve().parent / "cases").resolve()
    seen_ids: set[str] = set()
    repo_splits: dict[str, str] = {}
    cases: list[dict[str, Any]] = []
    for index, item in enumerate(manifest["cases"]):
        if not isinstance(item, dict):
            raise ValueError(f"cases[{index}] must be an object")
        required = {"case_id", "repository_id", "split", "diff_file", "adjudication", "expected_findings", "expected_no_findings"}
        if not required <= item.keys():
            raise ValueError(f"cases[{index}] is missing required fields")
        case_id, repo = item["case_id"], item["repository_id"]
        if not isinstance(case_id, str) or not re.fullmatch(r"CASE-[A-Za-z0-9-]{1,60}", case_id) or case_id in seen_ids:
            raise ValueError(f"cases[{index}] has an empty or duplicate case_id")
        if not isinstance(repo, str) or not repo:
            raise ValueError(f"cases[{index}] needs a repository_id")
        seen_ids.add(case_id)
        split = item["split"]
        if not isinstance(split, str) or split not in {"train", "validation", "test", "holdout"}:
            raise ValueError(f"case {case_id} has an unsupported split")
        if repo in repo_splits and repo_splits[repo] != split:
            raise ValueError(f"repository {repo} leaks across dataset splits")
        repo_splits[repo] = split
        if item["adjudication"] != "accepted":
            continue
        if split != split_filter:
            continue
        if not isinstance(item["diff_file"], str):
            raise ValueError(f"case {case_id} diff_file must be a string")
        diff_path = (case_root / item["diff_file"]).resolve()
        if not diff_path.is_relative_to(case_root) or not diff_path.is_file():
            raise ValueError(f"case {case_id} diff path is invalid")
        expected = item["expected_findings"]
        if not isinstance(expected, list) or not isinstance(item["expected_no_findings"], bool):
            raise ValueError(f"case {case_id} has invalid labels")
        if item["expected_no_findings"] != (len(expected) == 0):
            raise ValueError(f"case {case_id}: expected_no_findings disagrees with labels")
        cases.append({**item, "diff_path": diff_path})
    if not cases:
        raise ValueError("no adjudicated cases are available for scoring")

    counts = Counter(tp=0, fp=0, fn=0)
    groups: dict[str, Counter] = defaultdict(Counter)
    case_results = []
    critical_fn = 0
    for case in cases:
        prediction_path = predictions_dir / f"{case['case_id']}.json"
        if not prediction_path.is_file():
            raise ValueError(f"prediction is missing for case {case['case_id']}")
        prediction = validate_report(_load(prediction_path))
        source = case.get("source", {})
        revision = source.get("revision") if isinstance(source, dict) else None
        if isinstance(revision, str) and re.fullmatch(r"[a-fA-F0-9]{7,64}", revision):
            if prediction["commit_sha"] != revision.lower():
                raise ValueError(f"prediction for {case['case_id']} is for a different commit")
        predicted = prediction["findings"]
        expected = case["expected_findings"]
        available = set(range(len(predicted)))
        tp = 0
        for label in expected:
            if not isinstance(label, dict) or not isinstance(label.get("line_range"), list) or len(label["line_range"]) != 2:
                raise ValueError(f"case {case['case_id']} contains an invalid finding label")
            start, end = label["line_range"]
            if (not isinstance(label.get("file"), str) or not label["file"]
                    or not isinstance(label.get("rule_id"), str) or not label["rule_id"]
                    or not isinstance(label.get("category"), str) or label["category"] not in CATEGORIES
                    or not isinstance(label.get("severity"), str) or label["severity"] not in SEVERITIES
                    or type(start) is not int or type(end) is not int or start < 1 or end < start):
                raise ValueError(f"case {case['case_id']} contains an invalid finding label")
            found = next((i for i in sorted(available) if _matches(label, predicted[i])), None)
            group = f"{label.get('category', 'unknown')}:{label.get('severity', 'unknown')}"
            if found is None:
                counts["fn"] += 1
                groups[group]["fn"] += 1
                if label.get("severity") == "critical":
                    critical_fn += 1
            else:
                available.remove(found)
                tp += 1
                counts["tp"] += 1
                groups[group]["tp"] += 1
        fp = len(available)
        counts["fp"] += fp
        for i in available:
            finding = predicted[i]
            groups[f"{finding['category']}:{finding['severity']}"]["fp"] += 1
        case_results.append({"case_id": case["case_id"], "split": case["split"],
                             "expected": len(expected), "predicted": len(predicted),
                             "tp": tp, "fp": fp, "fn": len(expected) - tp})

    precision_den = counts["tp"] + counts["fp"]
    recall_den = counts["tp"] + counts["fn"]
    precision = counts["tp"] / precision_den if precision_den else None
    recall = counts["tp"] / recall_den if recall_den else None
    by_category_severity = {}
    for key, value in sorted(groups.items()):
        group_precision_den = value["tp"] + value["fp"]
        group_recall_den = value["tp"] + value["fn"]
        by_category_severity[key] = {
            "counts": dict(value),
            "precision": value["tp"] / group_precision_den if group_precision_den else None,
            "recall": value["tp"] / group_recall_den if group_recall_den else None,
        }
    return {
        "dataset": str(manifest_path), "split": split_filter, "case_count": len(cases),
        "run_metadata": run_metadata or {},
        "counts": dict(counts),
        "precision": precision, "precision_95_wilson": _wilson(counts["tp"], precision_den),
        "recall": recall, "recall_95_wilson": _wilson(counts["tp"], recall_den),
        "false_positives_per_100_cases": counts["fp"] * 100 / len(cases),
        "critical_false_negatives": critical_fn,
        "by_category_severity": by_category_severity,
        "cases": case_results,
    }


def main() -> int:
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Score frozen review reports against adjudicated labels.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--split", choices=("train", "validation", "test", "holdout"), default="holdout")
    parser.add_argument("--metadata", type=Path, help="JSON with model, prompt, rule and skill versions")
    args = parser.parse_args()
    try:
        metadata = _load(args.metadata) if args.metadata else {}
        if not isinstance(metadata, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in metadata.items()):
            raise ValueError("run metadata must be an object of string values")
        report = evaluate(args.manifest, args.predictions, run_metadata=metadata, split_filter=args.split)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, ReportError) as exc:
        print(f"pruefstand-regression-eval: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
