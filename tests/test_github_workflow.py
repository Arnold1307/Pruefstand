import re
import unittest
from pathlib import Path

WORKFLOW_PATH = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "pruefstand.yml"


class GitHubWorkflowContractTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(
            WORKFLOW_PATH.is_file(),
            f"Workflow file does not exist at {WORKFLOW_PATH}",
        )
        self.content = WORKFLOW_PATH.read_text(encoding="utf-8")

    def test_triggers_use_pull_request_not_pull_request_target(self):
        # Strict security contract: pull_request only, never pull_request_target
        self.assertRegex(self.content, r"\bon:\s*(\n\s+)?pull_request:")
        self.assertNotIn("pull_request_target", self.content)

    def test_default_permissions_are_read_only(self):
        # Root permissions must default to contents: read
        self.assertRegex(self.content, r"permissions:\s*(\n\s+)?contents:\s*read")
        self.assertNotIn("write-all", self.content)

    def test_concurrency_configured_with_cancel_in_progress(self):
        self.assertIn("concurrency:", self.content)
        self.assertRegex(self.content, r"cancel-in-progress:\s*true")

    def test_all_actions_pinned_to_full_commit_sha(self):
        # Every uses: line with an external action must specify a 40-char commit SHA
        uses_matches = re.findall(r"uses:\s*([^\s@]+)@([^\s#\n]+)", self.content)
        self.assertGreaterEqual(len(uses_matches), 2, "Workflow must use checkout and setup-python actions")
        for action, ref in uses_matches:
            self.assertTrue(
                re.fullmatch(r"[0-9a-fA-F]{40}", ref),
                f"Action '{action}@{ref}' is not pinned with a full 40-character commit SHA",
            )

    def test_jobs_include_unit_tests_and_review(self):
        self.assertRegex(self.content, r"\bunit-tests:\s*")
        self.assertRegex(self.content, r"\breview:\s*")
        # Python 3.12 support in unit tests
        self.assertIn("'3.12'", self.content)

    def test_base_branch_configuration_isolation(self):
        # Configuration must be read from the base branch, not unreviewed PR checkout (Review-Fokus 3)
        self.assertIn("git show", self.content)
        self.assertIn(".pruefstand.toml", self.content)

    def test_artifact_retention_days_configured(self):
        self.assertIn("retention-days:", self.content)
