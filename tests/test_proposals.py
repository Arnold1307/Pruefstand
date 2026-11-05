import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pruefstand.proposal_cli import draft_proposals, main


def _report(project: str, rule_id: str = "SEC-001", commit: str = "0123456789abcdef") -> dict:
    return {
        "schema_version": 2,
        "project": project,
        "commit_sha": commit,
        "rule_version": "v1",
        "findings": [{
            "id": f"f-{project}",
            "rule_id": rule_id,
            "file": "src/a.py",
            "line": 1,
            "category": "security",
            "severity": "high",
            "confidence": 0.5,
            "title": "Token in log",
            "explanation": "logged",
            "evidence": "log(token)",
            "status": "open",
        }],
    }


class DraftProposalTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, name: str, report: dict) -> Path:
        path = self.dir / name
        path.write_text(json.dumps(report), encoding="utf-8")
        return path

    def test_rule_needs_three_projects_by_default(self):
        paths = [self._write(f"r{i}.json", _report(f"proj-{i}")) for i in range(2)]
        self.assertEqual(draft_proposals(paths), [])

    def test_rule_across_three_projects_becomes_draft_requiring_approval(self):
        paths = [self._write(f"r{i}.json", _report(f"proj-{i}")) for i in range(3)]
        proposals = draft_proposals(paths)
        self.assertEqual(len(proposals), 1)
        proposal = proposals[0]
        self.assertEqual(proposal["status"], "draft")
        self.assertTrue(proposal["requires_human_approval"])
        self.assertEqual(proposal["rule_id"], "SEC-001")
        self.assertEqual(proposal["distinct_project_count"], 3)

    def test_minimum_projects_is_configurable(self):
        paths = [self._write(f"r{i}.json", _report(f"proj-{i}")) for i in range(2)]
        self.assertEqual(len(draft_proposals(paths, minimum_projects=2)), 1)


class ProposalCliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.reports = []
        for i in range(3):
            path = self.dir / f"r{i}.json"
            path.write_text(json.dumps(_report(f"proj-{i}")), encoding="utf-8")
            self.reports.append(str(path))

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, extra_args: list[str], env: dict[str, str] | None = None) -> tuple[int, str]:
        output = self.dir / "proposals.json"
        argv = ["pruefstand-rule-proposals", *self.reports, "--output", str(output), *extra_args]
        stderr = io.StringIO()
        with patch.dict(os.environ, env or {}, clear=False), patch("sys.argv", argv), patch("sys.stderr", stderr):
            code = main()
        return code, stderr.getvalue()

    def test_writes_schema_v1_document_locally(self):
        code, _ = self._run([])
        self.assertEqual(code, 0)
        document = json.loads((self.dir / "proposals.json").read_text(encoding="utf-8"))
        self.assertEqual(document["schema_version"], 1)
        self.assertEqual(len(document["proposals"]), 1)
        self.assertEqual(document["proposals"][0]["status"], "draft")

    def test_never_opens_a_network_connection(self):
        """Proposals are artifacts only: no URL or token in the environment triggers a request."""
        env = {
            "SKILL_PATH_PROPOSALS_URL": "https://skills.example/api/skills/rule-proposals",
            "SKILL_PATH_SERVICE_TOKEN": "must-not-be-sent",
        }
        with patch("urllib.request.urlopen") as mock_urlopen:
            code, _ = self._run([], env)
        self.assertEqual(code, 0)
        mock_urlopen.assert_not_called()

    def test_delivery_option_is_not_available(self):
        with self.assertRaises(SystemExit):
            with patch("sys.stderr", io.StringIO()):
                self._run(["--deliver-url", "https://skills.example/x"])

    def test_invalid_report_exits_two_and_names_no_output(self):
        bad = self.dir / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        argv_reports = [str(bad)]
        output = self.dir / "proposals.json"
        stderr = io.StringIO()
        with patch("sys.argv", ["pruefstand-rule-proposals", *argv_reports, "--output", str(output)]), \
                patch("sys.stderr", stderr):
            code = main()
        self.assertEqual(code, 2)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()


class EnvelopeInputTests(unittest.TestCase):
    """`pruefstand-agent --format json` writes an envelope; proposals must read the report inside it."""

    def test_agent_envelope_is_unwrapped(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = []
        for i in range(3):
            envelope = {"tool": "review", "model_used": False, "notes": [], "report": _report(f"proj-{i}"),
                        "review": {"estimated_effort": 1}}
            path = Path(tmp.name) / f"env{i}.json"
            path.write_text(json.dumps(envelope), encoding="utf-8")
            paths.append(path)
        proposals = draft_proposals(paths)
        self.assertEqual(len(proposals), 1)
        self.assertEqual(proposals[0]["distinct_project_count"], 3)
