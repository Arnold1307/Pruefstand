import tempfile
import unittest
from pathlib import Path

from pruefstand.spec import Criterion, Spec


class SpecCoverageTests(unittest.TestCase):
    def setUp(self):
        self.spec_data = {
            "spec_version": "factory-spec/v1",
            "ticket_id": "PROJ-101",
            "intent": "Implement idempotent checkout",
            "acceptance_criteria": [
                {
                    "id": "AC-1",
                    "description": "Payment requests with duplicate key return 409",
                    "critical": True,
                },
                {
                    "id": "AC-2",
                    "description": "Validate email address format",
                    "critical": False,
                },
                {
                    "id": "AC-3",
                    "description": "Send confirmation webhook",
                    "critical": True,
                },
            ],
        }

    def test_criterion_in_test_name_and_comment_is_belegt(self):
        from pruefstand.spec_coverage import coverage

        with tempfile.TemporaryDirectory() as tmp_dir:
            repo_root = Path(tmp_dir)
            test_file = repo_root / "tests" / "test_checkout.py"
            test_file.parent.mkdir(parents=True)
            test_file.write_text(
                "import unittest\n\n"
                "class CheckoutTests(unittest.TestCase):\n"
                "    def test_ac_1_duplicate_key_returns_409(self):\n"
                "        pass\n\n"
                "    def test_email_validation(self):\n"
                "        # AC-2: check valid email\n"
                "        pass\n",
                encoding="utf-8",
            )

            changed_files = [test_file]
            rows = coverage(self.spec_data, changed_files, repo_root=repo_root)

            by_id = {row.ac_id: row for row in rows}
            self.assertEqual(by_id["AC-1"].status, "belegt")
            self.assertIn("test_checkout.py", by_id["AC-1"].evidence or "")
            self.assertEqual(by_id["AC-2"].status, "belegt")
            self.assertIn("test_checkout.py", by_id["AC-2"].evidence or "")
            self.assertEqual(by_id["AC-3"].status, "nicht belegt")
            self.assertIsNone(by_id["AC-3"].evidence)

    def test_critical_criterion_without_evidence_generates_finding(self):
        from pruefstand.spec_coverage import coverage, coverage_findings

        with tempfile.TemporaryDirectory() as tmp_dir:
            repo_root = Path(tmp_dir)
            test_file = repo_root / "tests" / "test_checkout.py"
            test_file.parent.mkdir(parents=True)
            test_file.write_text(
                "def test_something(): pass\n",
                encoding="utf-8",
            )

            rows = coverage(self.spec_data, [test_file], repo_root=repo_root)
            findings = coverage_findings(rows)

            # AC-1 and AC-3 are critical and not covered; AC-2 is not critical so no finding
            critical_ids = [f["title"] for f in findings]
            self.assertTrue(any("AC-1" in title for title in critical_ids))
            self.assertTrue(any("AC-3" in title for title in critical_ids))
            self.assertFalse(any("AC-2" in title for title in critical_ids))
            for f in findings:
                self.assertEqual(f["category"], "tests")  # Berichtsvertrag v2
                self.assertEqual(f["severity"], "high")
                self.assertIsNotNone(f.get("evidence"))
