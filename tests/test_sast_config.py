import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "pruefstand.yml"
SEMGREP_LOCK_PATH = REPO_ROOT / "security" / "semgrep-rules.lock"


class SastConfigContractTests(unittest.TestCase):
    def test_semgrep_rules_lock_exists_and_security_only(self):
        self.assertTrue(
            SEMGREP_LOCK_PATH.is_file(),
            f"semgrep-rules.lock must exist at {SEMGREP_LOCK_PATH}",
        )
        lock_content = SEMGREP_LOCK_PATH.read_text(encoding="utf-8").lower()
        # Security rules only; no style / formatting rules (MVP exclusion)
        self.assertIn("security", lock_content)
        self.assertNotIn("style", lock_content)
        self.assertNotIn("formatting", lock_content)
        self.assertNotIn("flake8", lock_content)

    def test_workflow_has_sast_jobs_with_pinned_tools_and_digests(self):
        self.assertTrue(WORKFLOW_PATH.is_file())
        content = WORKFLOW_PATH.read_text(encoding="utf-8")

        # Jobs exist
        self.assertRegex(content, r"\bsast-semgrep:\s*")
        self.assertRegex(content, r"\bsast-bandit:\s*")

        # Container images or packages must be pinned with sha256 or exact version
        # If container image used in semgrep/bandit job, must use @sha256:
        container_matches = re.findall(r"image:\s*([^\s\n]+)", content)
        for img in container_matches:
            self.assertIn("@sha256:", img, f"Container image '{img}' must be pinned with @sha256: digest")

        # Bandit exact version pinned
        self.assertRegex(content, r"bandit==\d+\.\d+\.\d+")

        # SARIF output configured
        self.assertIn("bandit.sarif", content)
        self.assertIn("semgrep.sarif", content)
