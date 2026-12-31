import json
import tempfile
import unittest
from pathlib import Path

from pruefstand.report import validate_report


def sample_report():
    return {
        "schema_version": 2,
        "project": "owner/repo",
        "commit_sha": "abcdef0123456789abcdef0123456789abcdef01",
        "rule_version": "prototype-1",
        "findings": [
            {
                "id": "F-1",
                "rule_id": "github-token",
                "file": "src/config.py",
                "line": 42,
                "category": "security",
                "severity": "high",
                "confidence": 0.99,
                "title": "GitHub token added",
                "explanation": "Eine neue Diff-Zeile passt auf eine lokale Secret-Erkennungsregel.",
                "evidence": "Deterministische Regel github-token hat in src/config.py:42 ausgelöst.",
                "status": "open",
            },
            {
                "id": "F-2",
                "rule_id": "missing-tests",
                "file": "docs/guide.md",
                "line": 0,
                "category": "testing",
                "severity": "medium",
                "confidence": 0.7,
                "title": "Missing tests for feature",
                "explanation": "No test files were touched in this change.",
                "evidence": "",
                "status": "open",
            },
            {
                "id": "F-3",
                "rule_id": "style-nit",
                "file": "src/spécial path/datei üöä.py",
                "line": 15,
                "category": "style",
                "severity": "low",
                "confidence": 0.5,
                "title": "Style issue",
                "explanation": "Line too long.",
                "evidence": "Line exceeds length limit.",
                "status": "open",
            },
        ],
    }


class SarifExportTests(unittest.TestCase):
    def test_schema_required_fields(self):
        from pruefstand.sarif import report_to_sarif

        rep = sample_report()
        sarif = report_to_sarif(rep)

        self.assertEqual(sarif["version"], "2.1.0")
        self.assertIn("sarif", sarif.get("$schema", "").lower())
        self.assertIsInstance(sarif.get("runs"), list)
        self.assertEqual(len(sarif["runs"]), 1)

        run = sarif["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "pruefstand")
        self.assertIsInstance(run["results"], list)
        self.assertEqual(len(run["results"]), len(rep["findings"]))

        # Check mapping of first finding
        res0 = run["results"][0]
        self.assertEqual(res0["ruleId"], "github-token")
        self.assertEqual(res0["level"], "error")  # high -> error
        self.assertIn("message", res0)
        self.assertIn("text", res0["message"])
        loc0 = res0["locations"][0]["physicalLocation"]
        self.assertEqual(loc0["artifactLocation"]["uri"], "src/config.py")
        self.assertEqual(loc0["region"]["startLine"], 42)

        # Check medium -> warning, low -> note
        res1 = run["results"][1]
        self.assertEqual(res1["level"], "warning")
        res2 = run["results"][2]
        self.assertEqual(res2["level"], "note")

    def test_finding_without_line_has_no_zero_start_line(self):
        from pruefstand.sarif import report_to_sarif

        rep = sample_report()
        sarif = report_to_sarif(rep)
        res1 = sarif["runs"][0]["results"][1]

        # Finding with line 0 must not output startLine: 0 (SARIF specifies startLine >= 1)
        loc = res1.get("locations", [{}])[0].get("physicalLocation", {})
        if "region" in loc:
            self.assertGreaterEqual(loc["region"].get("startLine", 1), 1)

    def test_secret_token_never_in_sarif_output(self):
        from pruefstand.sarif import report_to_sarif

        secret_token = "ghp_SECRETTOKEN1234567890abcdef12345678"
        rep = sample_report()
        rep["findings"][0]["evidence"] = f"Value was {secret_token}"
        rep["findings"][0]["explanation"] = f"Found {secret_token} in file"

        sarif = report_to_sarif(rep)
        serialized = json.dumps(sarif)
        self.assertNotIn(secret_token, serialized)

    def test_special_character_filenames(self):
        from pruefstand.sarif import report_to_sarif

        rep = sample_report()
        sarif = report_to_sarif(rep)
        res2 = sarif["runs"][0]["results"][2]
        uri = res2["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
        self.assertEqual(uri, "src/spécial path/datei üöä.py")

    def test_scan_cli_sarif_option(self):
        from pruefstand.scan_cli import main as scan_main

        diff_content = """diff --git a/app.env b/app.env
--- a/app.env
+++ b/app.env
@@ -0,0 +1 @@
+API_TOKEN="synthetic-value-1234567890"
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            diff_file = Path(tmpdir) / "test.diff"
            diff_file.write_text(diff_content, encoding="utf-8")
            sarif_file = Path(tmpdir) / "report.sarif"

            argv = [
                str(diff_file),
                "--project", "owner/repo",
                "--commit", "abcdef0123456789abcdef0123456789abcdef01",
                "--sarif", str(sarif_file),
            ]
            exit_code = scan_main(argv)
            self.assertEqual(exit_code, 0)
            self.assertTrue(sarif_file.is_file())
            sarif_data = json.loads(sarif_file.read_text(encoding="utf-8"))
            self.assertEqual(sarif_data["version"], "2.1.0")
            self.assertGreaterEqual(len(sarif_data["runs"][0]["results"]), 1)
