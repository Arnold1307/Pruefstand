import json
import tempfile
import unittest
from pathlib import Path

from pruefstand.regression_eval import evaluate
from pruefstand.regression_manifest import validate_manifest


ROOT = Path(__file__).resolve().parents[1]


def prediction(file="src/a.py", line=4, commit_sha="abcdef012345"):
    return {
        "schema_version": 2, "project": "eval/CASE-0001", "commit_sha": commit_sha, "rule_version": "r1",
        "findings": [{"id": "P-1", "rule_id": "null-check", "file": file, "line": line,
                      "category": "bug", "severity": "high", "confidence": 0.8,
                      "title": "Missing check", "explanation": "Value may be null.",
                      "evidence": "Changed line reads the value.", "status": "open"}],
    }


def make_case(case_id="CASE-0001", repo="repo-a", split="holdout", diff="case.diff",
              expected_findings=None, expected_no_findings=False, reviewers=None,
              adjudication="accepted", revision="abcdef012345"):
    if expected_findings is None:
        expected_findings = [{
            "file": "src/a.py", "rule_id": "null-check",
            "category": "bug", "severity": "high",
            "line_range": [3, 5], "rationale": "Missing null guard.",
        }]
    return {
        "case_id": case_id,
        "repository_id": repo,
        "split": split,
        "language": "python",
        "diff_file": diff,
        "source": {
            "kind": "synthetic",
            "revision": revision,
            "license": "CC0-1.0",
            "transforms": ["synthetic canary values"],
        },
        "expected_findings": expected_findings,
        "expected_no_findings": expected_no_findings,
        "abstention_reason": None,
        "reviewers": reviewers or ["reviewer-a", "reviewer-b"],
        "adjudication": adjudication,
    }


class RegressionEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "cases").mkdir()
        (self.root / "cases" / "case.diff").write_text("diff", encoding="utf-8")
        self.manifest_data = {
            "schema_version": 1,
            "dataset_version": "2026.1",
            "label_policy_version": "policy-v1",
            "cases": [make_case()],
        }
        (self.root / "manifest.json").write_text(json.dumps(self.manifest_data), encoding="utf-8")
        self.predictions = self.root / "predictions"
        self.predictions.mkdir()
        (self.predictions / "CASE-0001.json").write_text(json.dumps(prediction()), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_matches_require_same_file_rule_class_and_overlapping_line(self):
        result = evaluate(self.root / "manifest.json", self.predictions)
        self.assertEqual(result["counts"], {"tp": 1, "fp": 0, "fn": 0})

        (self.predictions / "CASE-0001.json").write_text(
            json.dumps(prediction(file="src/wrong.py")), encoding="utf-8")
        result = evaluate(self.root / "manifest.json", self.predictions)
        self.assertEqual(result["counts"], {"tp": 0, "fp": 1, "fn": 1})

    def test_missing_prediction_is_invalid_even_for_a_negative_case(self):
        (self.predictions / "CASE-0001.json").unlink()
        with self.assertRaisesRegex(ValueError, "prediction is missing"):
            evaluate(self.root / "manifest.json", self.predictions)

    def test_rejects_repository_leakage_across_splits(self):
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        second = make_case(case_id="CASE-0002", repo="repo-a", split="train")
        manifest["cases"].append(second)
        (self.root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "leaks across dataset splits"):
            evaluate(self.root / "manifest.json", self.predictions)

    def test_templates_and_manifest_validation(self):
        case_template = json.loads((ROOT / "eval" / "regression" / "case.template.json").read_text(encoding="utf-8"))
        manifest_template = json.loads((ROOT / "eval" / "regression" / "manifest.template.json").read_text(encoding="utf-8"))
        # Manifest with template case validates cleanly
        manifest_with_case = dict(manifest_template, cases=[case_template])
        self.assertEqual(validate_manifest(manifest_with_case), manifest_with_case)

    def test_manifest_validation_rejects_single_reviewer_or_invalid_versions(self):
        invalid_manifest = dict(self.manifest_data, cases=[make_case(reviewers=["solo-reviewer"])])
        with self.assertRaisesRegex(ValueError, "reviewers must contain at least two distinct"):
            validate_manifest(invalid_manifest)

        invalid_version = dict(self.manifest_data, dataset_version="")
        with self.assertRaisesRegex(ValueError, "dataset_version must be a non-empty string"):
            validate_manifest(invalid_version)


if __name__ == "__main__":
    unittest.main()
