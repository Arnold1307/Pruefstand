import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEPENDABOT_PATH = REPO_ROOT / ".github" / "dependabot.yml"
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "pruefstand.yml"


class DepsConfigContractTests(unittest.TestCase):
    def test_dependabot_config_exists_and_covers_actions_and_pip(self):
        self.assertTrue(
            DEPENDABOT_PATH.is_file(),
            f"dependabot.yml must exist at {DEPENDABOT_PATH}",
        )
        content = DEPENDABOT_PATH.read_text(encoding="utf-8")
        self.assertIn("version: 2", content)
        self.assertIn("github-actions", content)
        self.assertIn("pip", content)

    def test_workflow_has_deps_job_with_sbom_and_osv_lockfile_handling(self):
        self.assertTrue(WORKFLOW_PATH.is_file())
        content = WORKFLOW_PATH.read_text(encoding="utf-8")

        # deps job exists
        self.assertRegex(content, r"\bdeps:\s*")

        # SBOM creation and validation
        self.assertIn("python -m pruefstand.security_cli", content)
        # pruefstand.license_policy has no __main__, so calling it with -m is a silent no-op.
        # The license check runs through security_cli --license-check.
        self.assertNotIn("python -m pruefstand.license_policy", content)
        self.assertIn("python -m pruefstand.security_cli --license-check", content)

        # OSV scanner and lockfile detection requirement
        self.assertIn("osv", content.lower())
        # Does not fail silently when lockfile is missing, but announces "nicht geprüft"
        self.assertIn("nicht geprüft", content)
