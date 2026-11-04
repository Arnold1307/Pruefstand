import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pruefstand.handoff_cli import main as handoff_main
from pruefstand.security_cli import create_sbom
from pruefstand.security_cli import validate_sbom


class SecurityAndHandoffTests(unittest.TestCase):
    def test_sbom_marks_missing_project_license_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory) / "pyproject.toml"
            project.write_text('[project]\nname="sample-app"\nversion="1.2.3"\ndependencies=[]\n', encoding="utf-8")
            sbom = create_sbom(project)
        self.assertEqual(sbom["bomFormat"], "CycloneDX")
        self.assertEqual(sbom["specVersion"], "1.5")
        self.assertEqual(sbom["components"][0]["properties"][0]["value"], "NOASSERTION")

    def test_sbom_validation_rejects_non_cyclonedx_or_missing_application(self):
        with self.assertRaisesRegex(ValueError, "CycloneDX"):
            validate_sbom({"bomFormat": "Other", "components": []})
        with self.assertRaisesRegex(ValueError, "application"):
            validate_sbom({"bomFormat": "CycloneDX", "specVersion": "1.5", "components": []})

    def test_generated_sbom_passes_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory) / "pyproject.toml"
            project.write_text('[project]\nname="sample-app"\nversion="1.2.3"\ndependencies=[]\n', encoding="utf-8")
            sbom = create_sbom(project)
        self.assertEqual(validate_sbom(sbom), [])

    def test_handoff_is_prepared_and_requires_human_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            output = root / "handoff.json"
            source.write_text(json.dumps({
                "schema_version": 2, "project": "team/repo", "commit_sha": "abcdef012345",
                "rule_version": "r1", "findings": [],
            }), encoding="utf-8")
            with patch("sys.argv", ["pruefstand-handoff", str(source), "--output", str(output), "--task-id", "task-1"]):
                self.assertEqual(handoff_main(), 0)
            handoff = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(handoff["delivery"]["status"], "prepared")
        self.assertIs(handoff["delivery"]["human_review_required"], True)
        self.assertEqual(handoff["source"]["task_id"], "task-1")


if __name__ == "__main__":
    unittest.main()
