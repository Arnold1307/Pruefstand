import json
import os
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTION_FILE = ROOT / "action.yml"

VALID_MARKETPLACE_COLORS = {
    "white", "yellow", "blue", "green", "orange", "red", "purple", "gray-dark"
}
VALID_MARKETPLACE_ICONS = {
    "activity", "airplay", "alert-circle", "alert-octagon", "alert-triangle",
    "align-center", "align-justify", "align-left", "align-right", "anchor",
    "aperture", "archive", "arrow-down-circle", "arrow-down-left",
    "arrow-down-right", "arrow-down", "arrow-left-circle", "arrow-left",
    "arrow-right-circle", "arrow-right", "arrow-up-circle", "arrow-up-left",
    "arrow-up-right", "arrow-up", "at-sign", "award", "bar-chart-2",
    "bar-chart", "battery-charging", "battery", "bell-off", "bell", "bluetooth",
    "book-open", "book", "bookmark", "box", "briefcase", "calendar",
    "camera-off", "camera", "cast", "check-circle", "check-square", "check",
    "chevron-down", "chevron-left", "chevron-right", "chevron-up",
    "chevrons-down", "chevrons-left", "chevrons-right", "chevrons-up", "circle",
    "clipboard", "clock", "cloud-drizzle", "cloud-lightning", "cloud-off",
    "cloud-rain", "cloud-snow", "cloud", "code", "command", "compass", "copy",
    "corner-down-left", "corner-down-right", "corner-left-down",
    "corner-left-up", "corner-right-down", "corner-right-up", "corner-up-left",
    "corner-up-right", "cpu", "credit-card", "crop", "crosshair", "database",
    "delete", "disc", "dollar-sign", "download-cloud", "download", "droplet",
    "edit-2", "edit-3", "edit", "external-link", "eye-off", "eye",
    "fast-forward", "feather", "file-minus", "file-plus", "file-text", "file",
    "film", "filter", "flag", "folder-minus", "folder-plus", "folder", "gift",
    "git-branch", "git-commit", "git-merge", "git-pull-request", "globe",
    "grid", "hard-drive", "hash", "headphones", "heart", "help-circle", "home",
    "image", "inbox", "info", "italic", "layers", "layout", "life-buoy",
    "link-2", "link", "list", "loader", "lock", "log-in", "log-out", "mail",
    "map-pin", "map", "maximize-2", "maximize", "mic-off", "mic",
    "minimize-2", "minimize", "minus-circle", "minus-square", "minus",
    "monitor", "moon", "more-horizontal", "more-vertical", "move", "music",
    "navigation-2", "navigation", "octagon", "package", "paperclip",
    "pause-circle", "pause", "percent", "phone-call", "phone-forwarded",
    "phone-incoming", "phone-missed", "phone-off", "phone-outgoing", "phone",
    "pie-chart", "play-circle", "play", "plus-circle", "plus-square", "plus",
    "pocket", "power", "printer", "radio", "refresh-ccw", "refresh-cw", "repeat",
    "rewind", "rotate-ccw", "rotate-cw", "rss", "save", "scissors", "search",
    "send", "server", "settings", "share-2", "share", "shield-off", "shield",
    "shopping-bag", "shopping-cart", "shuffle", "sidebar", "skip-back",
    "skip-forward", "slash", "sliders", "smartphone", "speaker", "square",
    "star", "stop-circle", "sun", "sunrise", "sunset", "tablet", "tag", "target",
    "terminal", "thermometer", "thumbs-down", "thumbs-up", "toggle-left",
    "toggle-right", "trash-2", "trash", "trending-down", "trending-up",
    "triangle", "truck", "tv", "type", "umbrella", "underline", "unlock",
    "upload-cloud", "upload", "user-check", "user-minus", "user-plus", "user-x",
    "user", "users", "video-off", "video", "volume-1", "volume-2", "volume-x",
    "volume", "watch", "wifi-off", "wifi", "wind", "x-circle", "x-square", "x",
    "zap-off", "zap", "zoom-in", "zoom-out"
}


class GitHubActionContractTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(ACTION_FILE.is_file(), f"action.yml must exist at repo root: {ACTION_FILE}")
        self.content = ACTION_FILE.read_text(encoding="utf-8")

    def test_marketplace_metadata_present(self):
        # name and description are mandatory for GitHub Action & Marketplace
        name_match = re.search(r"^name:\s*['\"]?([^'\"\n]+)['\"]?", self.content, re.MULTILINE)
        self.assertIsNotNone(name_match, "action.yml must specify 'name'")
        self.assertTrue(len(name_match.group(1).strip()) > 0)

        desc_match = re.search(r"^description:\s*['\"]?([^'\"\n]+)['\"]?", self.content, re.MULTILINE)
        self.assertIsNotNone(desc_match, "action.yml must specify 'description'")
        self.assertTrue(len(desc_match.group(1).strip()) > 0)

        author_match = re.search(r"^author:\s*['\"]?([^'\"\n]+)['\"]?", self.content, re.MULTILINE)
        self.assertIsNotNone(author_match, "action.yml must specify 'author'")

    def test_branding_has_valid_icon_and_color(self):
        # Branding is required to publish on the GitHub Marketplace
        self.assertIn("branding:", self.content)
        icon_match = re.search(r"icon:\s*['\"]?([a-zA-Z0-9\-_]+)['\"]?", self.content)
        self.assertIsNotNone(icon_match, "branding must include icon")
        icon = icon_match.group(1).strip()
        self.assertIn(icon, VALID_MARKETPLACE_ICONS, f"Icon '{icon}' is not in GitHub Marketplace allowed icons")

        color_match = re.search(r"color:\s*['\"]?([a-zA-Z0-9\-_]+)['\"]?", self.content)
        self.assertIsNotNone(color_match, "branding must include color")
        color = color_match.group(1).strip()
        self.assertIn(color, VALID_MARKETPLACE_COLORS, f"Color '{color}' is not in GitHub Marketplace allowed colors")

    def test_runs_using_composite(self):
        # Composite action runs natively on runner without container build overhead
        self.assertRegex(self.content, r"runs:\s*(\n\s+)?using:\s*['\"]?composite['\"]?")

    def test_declares_core_inputs_and_outputs(self):
        for expected_input in ("command", "sarif-output", "step-summary"):
            self.assertIn(f"{expected_input}:", self.content, f"Input '{expected_input}' must be declared")

        for expected_output in ("sarif-path", "report-path", "change-doc-path", "gate-passed"):
            self.assertIn(f"{expected_output}:", self.content, f"Output '{expected_output}' must be declared")


    def test_action_takes_no_token(self):
        # Der Diff kommt aus dem Checkout. Ein Token, das nichts bewirkt, wird nicht verlangt.
        self.assertNotIn("github-token", self.content)
        self.assertNotIn("GITHUB_TOKEN", self.content)


class ActionRunnerTests(unittest.TestCase):
    def test_action_runner_executes_scan_and_produces_outputs(self):
        from pruefstand.action_runner import run_action

        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            diff_file = tmppath / "test.diff"
            diff_file.write_text(
                "--- a/file.py\n+++ b/file.py\n@@ -1,1 +1,2 @@\n print('hello')\n+token = 'xyz'\n",
                encoding="utf-8",
            )
            sarif_file = tmppath / "out.sarif"
            report_file = tmppath / "out.json"
            change_doc_file = tmppath / "change.md"
            step_summary_file = tmppath / "step_summary.md"
            github_output_file = tmppath / "github_output.txt"

            env = {
                "INPUT_COMMAND": "review",
                "INPUT_DIFF_FILE": str(diff_file),
                "INPUT_SARIF_OUTPUT": str(sarif_file),
                "INPUT_REPORT_OUTPUT": str(report_file),
                "INPUT_CHANGE_DOC_OUTPUT": str(change_doc_file),
                "INPUT_STEP_SUMMARY": "true",
                "INPUT_FAIL_ON_FINDINGS": "false",
                "GITHUB_STEP_SUMMARY": str(step_summary_file),
                "GITHUB_OUTPUT": str(github_output_file),
                "GITHUB_REPOSITORY": "testorg/testrepo",
                "GITHUB_SHA": "0123456789abcdef0123456789abcdef01234567",
            }

            exit_code = run_action(env)
            self.assertEqual(exit_code, 0)
            self.assertTrue(sarif_file.is_file(), "SARIF output file should exist")
            self.assertTrue(report_file.is_file(), "JSON report output file should exist")
            self.assertTrue(change_doc_file.is_file(), "Change doc file should exist")
            self.assertTrue(step_summary_file.is_file(), "Step summary file should be written")

            # Check outputs in GITHUB_OUTPUT
            gh_out_content = github_output_file.read_text(encoding="utf-8")
            self.assertIn(f"sarif-path={sarif_file}", gh_out_content)
            self.assertIn(f"report-path={report_file}", gh_out_content)
            self.assertIn("gate-passed=", gh_out_content)

            # Check SARIF valid JSON and schema
            sarif_data = json.loads(sarif_file.read_text(encoding="utf-8"))
            self.assertEqual(sarif_data.get("version"), "2.1.0")

            # Step summary contains markdown
            summary_content = step_summary_file.read_text(encoding="utf-8")
            self.assertIn("Prüfstand", summary_content)

    def test_action_runner_cli_main_supports_args(self):
        from pruefstand.action_runner import main

        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            diff_file = tmppath / "test.diff"
            diff_file.write_text("--- a/f.py\n+++ b/f.py\n@@ -0,0 +1 @@\n+x = 1\n", encoding="utf-8")
            sarif_file = tmppath / "out.sarif"
            with self.assertRaises(SystemExit) as cm:
                main(["--diff-file", str(diff_file), "--sarif-output", str(sarif_file), "--command", "scan",
                      "--report-output", str(tmppath / "r.json"), "--change-doc-output", str(tmppath / "c.md")])
            self.assertEqual(cm.exception.code, 0)
            self.assertTrue(sarif_file.is_file())


if __name__ == "__main__":
    unittest.main()
