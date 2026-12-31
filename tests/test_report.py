import json
import tempfile
import unittest
from pathlib import Path

from pruefstand.diff_scan import scan_unified_diff
from pruefstand.eval_cli import evaluate
from pruefstand.report import ReportError, validate_report


def report():
    return {
        "schema_version": 2,
        "project": "group/project",
        "commit_sha": "abcdef0123456789",
        "rule_version": "v1",
        "findings": [{
            "id": "F-1", "rule_id": "unchecked-null", "file": "src/app.py", "line": 8, "category": "bug",
            "severity": "high", "confidence": 0.91, "title": "Unchecked value",
            "explanation": "The value may be null.", "evidence": "Reproducer fails.", "status": "open",
        }],
    }


class ReportValidationTests(unittest.TestCase):
    def test_normalizes_sha_and_confidence(self):
        result = validate_report(report())
        self.assertEqual(result["commit_sha"], "abcdef0123456789")
        self.assertIsInstance(result["findings"][0]["confidence"], float)

    def test_rejects_unknown_top_level_field(self):
        value = report()
        value["write_to_gitlab"] = True
        with self.assertRaisesRegex(ReportError, "unknown report fields"):
            validate_report(value)

    def test_rejects_boolean_schema_version(self):
        value = report()
        value["schema_version"] = True
        with self.assertRaisesRegex(ReportError, "integer 2"):
            validate_report(value)

    def test_rejects_null_evidence_to_match_schema(self):
        value = report()
        value["findings"][0]["evidence"] = None
        with self.assertRaisesRegex(ReportError, "evidence must be a string"):
            validate_report(value)

    def test_accepts_empty_evidence_string(self):
        value = report()
        value["findings"][0]["evidence"] = ""
        self.assertEqual(validate_report(value)["findings"][0]["evidence"], "")

    def test_rejects_unknown_finding_field(self):
        value = report()
        value["findings"][0]["command"] = "merge"
        with self.assertRaisesRegex(ReportError, "unknown fields"):
            validate_report(value)

    def test_rejects_duplicate_ids(self):
        value = report()
        value["findings"].append(dict(value["findings"][0]))
        with self.assertRaisesRegex(ReportError, "duplicate finding id"):
            validate_report(value)

    def test_rejects_invalid_confidence_and_line(self):
        value = report()
        value["findings"][0]["confidence"] = 1.2
        with self.assertRaisesRegex(ReportError, "confidence"):
            validate_report(value)
        value = report()
        value["findings"][0]["line"] = True
        with self.assertRaisesRegex(ReportError, "line"):
            validate_report(value)

    def test_rejects_pathological_commit_sha(self):
        value = report()
        value["commit_sha"] = "main"
        with self.assertRaisesRegex(ReportError, "commit_sha"):
            validate_report(value)


class DiffScanTests(unittest.TestCase):
    def test_detects_new_credential_and_redacts_value(self):
        diff = """diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -1,2 +1,2 @@
 safe = True
-api_key = "old-value-should-not-count"
+api_key = "supersecret-value-123"
"""
        result = scan_unified_diff(diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1")
        self.assertEqual(len(result["findings"]), 1)
        finding = result["findings"][0]
        self.assertEqual(finding["file"], "config.py")
        self.assertEqual(finding["rule_id"], "credential-assignment")
        self.assertEqual(finding["line"], 2)
        self.assertNotIn("supersecret-value-123", str(finding))
        self.assertIn("nicht gespeichert", finding["evidence"])

    def test_ignores_removed_and_context_lines(self):
        diff = """diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -1,2 +1,2 @@
-password = "old-secret-value-123"
 context = "password = 'still-only-context'"
"""
        result = scan_unified_diff(diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1")
        self.assertEqual(result["findings"], [])

    def test_detects_private_key_marker(self):
        diff = """diff --git a/key.pem b/key.pem
--- /dev/null
+++ b/key.pem
@@ -0,0 +1 @@
+-----BEGIN PRIVATE KEY-----
"""
        result = scan_unified_diff(diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1")
        self.assertEqual(result["findings"][0]["severity"], "high")
        self.assertEqual(result["findings"][0]["line"], 1)

    def test_added_source_line_resembling_file_header_is_not_a_header(self):
        diff = """diff --git a/config.py b/config.py
--- /dev/null
+++ b/config.py
@@ -0,0 +1,2 @@
++ b/this-is-source-content
+api_key = "synthetic-secret-value-123"
"""
        result = scan_unified_diff(diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1")
        self.assertEqual(len(result["findings"]), 1)
        self.assertEqual(result["findings"][0]["file"], "config.py")
        self.assertEqual(result["findings"][0]["line"], 2)

    def test_ignores_placeholder_assignments(self):
        diff = """diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -0,0 +1 @@
+api_key = "your_api_key_here"
"""
        result = scan_unified_diff(diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1")
        self.assertEqual(result["findings"], [])

    def test_detects_unquoted_environment_secret(self):
        diff = """diff --git a/.env b/.env
--- /dev/null
+++ b/.env
@@ -0,0 +1 @@
+ACCESS_TOKEN=ab12cd34ef56gh78ij90kl12
"""
        result = scan_unified_diff(diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1")
        self.assertEqual(len(result["findings"]), 1)
        self.assertNotIn("ab12cd34ef56gh78ij90kl12", str(result))

    def test_detects_credential_variable_with_prefix(self):
        diff = """diff --git a/config.py b/config.py
--- /dev/null
+++ b/config.py
@@ -0,0 +1 @@
+payment_token = \"synthetic-long-secret-123\"
"""
        result = scan_unified_diff(diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1")
        self.assertEqual(len(result["findings"]), 1)
        self.assertNotIn("synthetic-long-secret-123", str(result))

    def test_placeholder_word_inside_secret_does_not_suppress_detection(self):
        diff = """diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -0,0 +1 @@
+api_key = "example-prod-actual-secret-12345"
"""
        result = scan_unified_diff(diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1")
        self.assertEqual(len(result["findings"]), 1)

    def test_finding_id_is_stable(self):
        diff = """diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -0,0 +1 @@
+api_key = "stable-secret-value-12345"
"""
        first = scan_unified_diff(diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1")
        second = scan_unified_diff(diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1")
        self.assertEqual(first["findings"][0]["id"], second["findings"][0]["id"])

    def test_diff_size_limit(self):
        with self.assertRaisesRegex(ValueError, "5 MB"):
            scan_unified_diff("x" * 5_000_001, project="p", commit_sha="abcdef0", rule_version="r1")

    def test_diff_line_limit(self):
        with self.assertRaisesRegex(ValueError, "250000 lines"):
            scan_unified_diff("\n" * 250_001, project="p", commit_sha="abcdef0", rule_version="r1")

    def test_finding_limit_aborts_without_returning_partial_report(self):
        header = "diff --git a/config b/config\n--- a/config\n+++ b/config\n@@ -0,0 +1,501 @@\n"
        changed = ''.join('+api_key = "synthetic-credential-value-123"\n' for _ in range(501))
        with self.assertRaisesRegex(ValueError, "more than 500 findings"):
            scan_unified_diff(header + changed, project="p", commit_sha="abcdef0", rule_version="r1")


class SmokeEvalTests(unittest.TestCase):
    def test_synthetic_smoke_corpus_has_no_mismatches(self):
        root = Path(__file__).resolve().parents[1]
        result = evaluate(root / "eval" / "manifest.json")
        self.assertEqual(result["case_count"], 10)
        self.assertEqual(result["findings"]["false_positive"], 0)
        self.assertEqual(result["findings"]["false_negative"], 0)
        self.assertEqual(result["precision"], 1.0)
        self.assertEqual(result["recall"], 1.0)

    def test_eval_reports_undefined_metrics_for_negative_only_corpus(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            cases = root / "cases"
            cases.mkdir()
            (cases / "clean.diff").write_text("", encoding="utf-8")
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "cases": [{"name": "clean", "diff": "clean.diff", "expected_rule_ids": []}],
            }), encoding="utf-8")

            result = evaluate(manifest)

        self.assertIsNone(result["precision"])
        self.assertIsNone(result["recall"])
        self.assertEqual(result["clean_negative_cases"], 1)

    def test_eval_manifest_rejects_boolean_schema_version(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            manifest = Path(temp_dir) / "manifest.json"
            manifest.write_text('{"schema_version": true, "cases": []}', encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "schema_version 1"):
                evaluate(manifest)


if __name__ == "__main__":
    unittest.main()
