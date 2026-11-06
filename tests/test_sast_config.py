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

        # Bandit 1.8.3 has no SARIF formatter; it must not be asked for one (the run died silently before).
        self.assertNotIn("bandit -r src/ --severity-level high -f sarif", content)
        self.assertNotIn("bandit -r src/ -f sarif", content)
        self.assertIn("bandit.json", content)
        self.assertIn("semgrep.sarif", content)
        # Semgrep blocks on findings; no shell-level "|| true" masking.
        self.assertIn("semgrep scan --config p/security-audit --error", content)
        self.assertNotIn("src/ || true", content)

    def test_secret_scan_is_blocking_read_only_cli_with_verified_checksum(self):
        content = WORKFLOW_PATH.read_text(encoding="utf-8")
        # The action needs PR API access and write-capable tokens; the CLI does not.
        self.assertNotIn("gitleaks/gitleaks-action", content)
        self.assertNotIn("continue-on-error: true", content)
        self.assertIn("sha256sum -c -", content)
        self.assertIn("9991e0b2903da4c8f6122b5c3186448b927a5da4deef1fe45271c3793f4ee29c", content)
        self.assertIn("gitleaks git --redact", content)
