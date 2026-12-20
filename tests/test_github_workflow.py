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
        # Strict security contract: pull_request only, never pull_request_target.
        # pull_request must be a key inside the top-level on: block (push may come first).
        on_block = re.search(r"(?ms)^on:\n(.*?)(?=^\S)", self.content)
        self.assertIsNotNone(on_block, "Workflow has no top-level on: block")
        self.assertRegex(on_block.group(1), r"(?m)^  pull_request:")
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
        # Configuration, spec and architecture must be read from the base branch, not unreviewed PR checkout (Review-Fokus 3)
        self.assertIn("git show", self.content)
        self.assertIn(".pruefstand.toml", self.content)
        self.assertIn("architecture.toml", self.content)

    def test_artifact_retention_days_configured(self):
        self.assertIn("retention-days:", self.content)

    def test_ai_review_job_environment_and_fork_exclusion(self):
        # AI review job must require the ai-review environment and exclude forks
        self.assertRegex(self.content, r"\bai-review:\s*")
        self.assertIn("environment: ai-review", self.content)
        # Check fork exclusion condition
        self.assertTrue(
            "github.event.pull_request.head.repo.full_name == github.repository" in self.content
            or "!github.event.pull_request.head.repo.fork" in self.content
        )
        # Model keys must not be referenced in review or unit-tests jobs without environment
        # Split content before ai-review job
        parts = self.content.split("ai-review:")
        before_ai_review = parts[0]
        self.assertNotIn("OPENROUTER_API_KEY", before_ai_review)

    def test_change_document_step_summary_and_artifact(self):
        # Change doc must be written to step summary and uploaded as artifact
        self.assertIn("pruefstand-change.md", self.content)
        self.assertIn("cat /tmp/pruefstand-change.md >> $GITHUB_STEP_SUMMARY", self.content)

    def test_architecture_check_runs_and_feeds_change_document(self):
        # Regression: the architecture check was a library only; the import graph was always empty.
        self.assertIn("python -m pruefstand.arch_cli", self.content)
        self.assertIn("git archive", self.content)
        self.assertIn("/tmp/pruefstand-arch.json", self.content)
        self.assertNotIn("render_change_doc(diff_stats, set(), set()", self.content)

    def test_architecture_rules_come_only_from_the_base_branch(self):
        # Regression: a fallback to examples/architecture.toml applied Prüfstand's own rules to other repositories.
        self.assertNotIn("examples/architecture.toml", self.content)
        self.assertIn('origin/${{ github.base_ref }}:architecture.toml', self.content)

    def test_no_path_filter_so_secret_scan_covers_docs_and_markdown(self):
        # Regression: paths-ignore on **.md skipped the secret scan for docs-only PRs,
        # so a credential pasted into a README was never scanned.
        self.assertNotIn("paths-ignore:", self.content)

    def test_change_document_is_built_by_a_tested_module(self):
        # Logic lives in pruefstand.change_cli (unit-tested), not in inline YAML Python.
        self.assertIn("python -m pruefstand.change_cli", self.content)
        self.assertNotIn("python -c \"", self.content)

    def test_spec_is_read_from_base_branch_markdown_first(self):
        self.assertIn("factory-spec.md factory-spec.json", self.content)
        self.assertIn('origin/${{ github.base_ref }}:$candidate', self.content)

    def test_action_dogfood_job_present(self):
        # The workflow must dogfood the repository's own action via uses: ./
        self.assertRegex(self.content, r"\baction-dogfood:\s*")
        self.assertIn("uses: ./", self.content)


RELEASE_WORKFLOW_PATH = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "release.yml"


class ReleaseWorkflowContractTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(
            RELEASE_WORKFLOW_PATH.is_file(),
            f"Release workflow does not exist at {RELEASE_WORKFLOW_PATH}",
        )
        self.content = RELEASE_WORKFLOW_PATH.read_text(encoding="utf-8")

    def test_triggered_on_version_tags(self):
        self.assertRegex(self.content, r"tags:\s*(\n\s+)?-\s*['\"]v\*['\"]")

    def test_checkout_pinned(self):
        uses_matches = re.findall(r"uses:\s*([^@\s]+)@([0-9a-fA-F]{40})", self.content)
        self.assertGreaterEqual(len(uses_matches), 2)

    def test_updates_major_tag_pointer(self):
        self.assertIn("MAJOR_TAG", self.content)
        self.assertIn("git tag", self.content)

