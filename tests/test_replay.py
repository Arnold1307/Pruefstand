"""Offline replay fixtures and local engine scoring."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pruefstand.replay import discover_cases, main, run_local, write_report


ROOT = Path(__file__).resolve().parents[1]
REPLAY_DIR = ROOT / "eval" / "replay"


def _write_case(root: Path, name: str, diff: str, expected: str) -> Path:
    case_dir = root / name
    case_dir.mkdir(parents=True)
    (case_dir / f"{name}.diff").write_text(diff, encoding="utf-8")
    (case_dir / "expected.toml").write_text(expected, encoding="utf-8")
    return case_dir


GITHUB_DIFF = """diff --git a/settings.txt b/settings.txt
--- a/settings.txt
+++ b/settings.txt
@@ -0,0 +1 @@
+ghp_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
"""

ORDINARY_DIFF = """diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -0,0 +1,2 @@
+retry_count = 3
+service_name = "claims-api"
"""


class ReplayFixtureTests(unittest.TestCase):
    def test_repo_fixtures_pass_local_engine(self):
        result = run_local(REPLAY_DIR)
        self.assertTrue(result["all_passed"], result)
        by_id = {item["case_id"]: item for item in result["cases"]}
        self.assertIn("github-token-shape", by_id)
        self.assertIn("ordinary-config", by_id)
        self.assertTrue(by_id["github-token-shape"]["getroffen"])
        self.assertEqual(by_id["github-token-shape"]["matched_rule_id"], "github-token")
        self.assertTrue(by_id["ordinary-config"]["getroffen"])
        self.assertTrue(by_id["ordinary-config"]["expected_no_finding"])

    def test_discover_cases_reads_expected_toml(self):
        cases = discover_cases(REPLAY_DIR)
        ids = {case["case_id"] for case in cases}
        self.assertEqual(ids, {"github-token-shape", "ordinary-config"})


class ReplayScoringTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_synthetic_hit_and_negative(self):
        _write_case(
            self.root,
            "github-token-shape",
            GITHUB_DIFF,
            'case_id = "github-token-shape"\nfile = "settings.txt"\nrule_id = "github-token"\n',
        )
        _write_case(
            self.root,
            "ordinary-config",
            ORDINARY_DIFF,
            'case_id = "ordinary-config"\nfile = "config.py"\nexpected_no_finding = true\n',
        )
        result = run_local(self.root)
        self.assertTrue(result["all_passed"], result)
        self.assertEqual(result["case_count"], 2)
        self.assertEqual(result["trefferquote"], 1.0)

    def test_missed_rule_fails_run(self):
        _write_case(
            self.root,
            "wrong-rule",
            GITHUB_DIFF,
            'case_id = "wrong-rule"\nfile = "settings.txt"\nrule_id = "aws-access-key"\n',
        )
        result = run_local(self.root)
        self.assertFalse(result["all_passed"])
        self.assertFalse(result["cases"][0]["getroffen"])
        self.assertEqual(result["cases"][0]["case_id"], "wrong-rule")

    def test_critical_finding_on_negative_case_fails(self):
        _write_case(
            self.root,
            "ordinary-config",
            ORDINARY_DIFF,
            'case_id = "ordinary-config"\nfile = "config.py"\nexpected_no_finding = true\n',
        )
        fake_findings = [{
            "id": "PS-SECRET-test",
            "rule_id": "injected-critical",
            "file": "config.py",
            "line": 1,
            "category": "security",
            "severity": "critical",
            "confidence": 1.0,
            "title": "injected",
            "explanation": "test",
            "evidence": "test",
            "status": "open",
        }]
        with mock.patch("pruefstand.replay.scan_unified_diff") as scan:
            scan.return_value = {
                "schema_version": 2,
                "project": "replay/ordinary-config",
                "commit_sha": "abcdef0123456789",
                "rule_version": "replay-1",
                "findings": fake_findings,
            }
            result = run_local(self.root)
        self.assertFalse(result["cases"][0]["getroffen"])
        self.assertTrue(result["unexpected_critical"])
        self.assertFalse(result["all_passed"])

    def test_write_report_writes_dated_and_latest(self):
        _write_case(
            self.root,
            "ordinary-config",
            ORDINARY_DIFF,
            'case_id = "ordinary-config"\nfile = "config.py"\nexpected_no_finding = true\n',
        )
        result = run_local(self.root)
        path = write_report(result, self.root)
        self.assertTrue(path.is_file())
        latest = self.root / "out" / "latest.json"
        self.assertTrue(latest.is_file())
        loaded = json.loads(latest.read_text(encoding="utf-8"))
        self.assertEqual(loaded["case_count"], 1)


class ReplayCliTests(unittest.TestCase):
    def test_local_engine_exit_zero_on_repo_fixtures(self):
        code = main(["--dir", str(REPLAY_DIR), "--engine", "local"])
        self.assertEqual(code, 0)
        latest = REPLAY_DIR / "out" / "latest.json"
        self.assertTrue(latest.is_file())
        payload = json.loads(latest.read_text(encoding="utf-8"))
        self.assertTrue(payload["all_passed"])

    def test_agent_without_key_exits_2(self):
        env = {k: v for k, v in os.environ.items() if k != "PRUEFSTAND_LLM_API_KEY"}
        with mock.patch.dict(os.environ, env, clear=True):
            code = main(["--dir", str(REPLAY_DIR), "--engine", "agent"])
        self.assertEqual(code, 2)

    def test_agent_without_key_prints_provider_not_approved(self):
        env = {k: v for k, v in os.environ.items() if k != "PRUEFSTAND_LLM_API_KEY"}
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch("sys.stderr", buf):
                code = main(["--engine", "agent"])
        self.assertEqual(code, 2)
        self.assertIn("provider_not_approved", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
