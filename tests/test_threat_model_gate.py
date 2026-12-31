import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from pruefstand.threat_model_gate import evaluate, main


_ROOT = Path(__file__).resolve().parents[1]
_DRAFT = _ROOT / "security" / "FEATURE_THREAT_MODEL_FEEDBACK.md"
_KEYS = {"severity", "path", "message"}
_SENSITIVE = (
    "web/index.html",
    "src/pruefstand/feedback.py",
    "schema/review-feedback.schema.json",
)


class ThreatModelGateTests(unittest.TestCase):
    def test_draft_structure_only_has_no_critical(self):
        code, stdout, stderr = _run(_DRAFT)
        findings = _parse(stdout)
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertTrue(findings)
        self.assertTrue(all(set(item) == _KEYS for item in findings))
        self.assertFalse(any(item["severity"] == "CRITICAL" for item in findings))
        self.assertTrue(all(item["severity"] == "HIGH" for item in findings))
        self.assertTrue(any(item["message"] == "owner is unassigned" for item in findings))

    def test_sensitive_change_without_model_is_critical_and_cli_exits_one(self):
        for model_text in (None, "", "   \n"):
            findings = evaluate(["web/index.html", "README.md"], model_text)
            self.assertEqual(len(findings), 1)
            self.assertEqual(set(findings[0]), _KEYS)
            self.assertEqual(findings[0]["severity"], "CRITICAL")
            self.assertEqual(findings[0]["path"], "web/index.html")
            self.assertEqual(findings[0]["message"], "missing threat model")
        findings = evaluate(
            ["README.md", r"web\index.html", "src/pruefstand/feedback.py"],
            None,
        )
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["path"], "web/index.html")
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "blank.md"
            model.write_text(" \n", encoding="utf-8")
            code, stdout, stderr = _run(model, "schema/review-feedback.schema.json")
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        parsed = _parse(stdout)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["severity"], "CRITICAL")
        self.assertEqual(parsed[0]["message"], "missing threat model")

    def test_sensitive_change_with_draft_has_no_critical(self):
        text = _DRAFT.read_text(encoding="utf-8")
        for path in _SENSITIVE:
            findings = evaluate([path], text)
            self.assertTrue(findings)
            self.assertFalse(any(item["severity"] == "CRITICAL" for item in findings))
            self.assertTrue(all(item["severity"] == "HIGH" for item in findings))
        code, stdout, stderr = _run(_DRAFT, "src/pruefstand/feedback.py")
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        parsed = _parse(stdout)
        self.assertFalse(any(item["severity"] == "CRITICAL" for item in parsed))
        self.assertTrue(any(item["severity"] == "HIGH" for item in parsed))

    def test_missing_abuse_cases_heading_is_critical(self):
        text = "## Data flows\n\n## abuse cases\n\n## Security verification\n"
        findings = evaluate(["web/app.js"], text)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "CRITICAL")
        self.assertEqual(findings[0]["message"], 'missing heading "Abuse cases"')
        bare = "# notes\n"
        messages = [item["message"] for item in evaluate(["web/"], bare)]
        self.assertEqual(messages, [
            'missing heading "Data flows"',
            'missing heading "Abuse cases"',
            'missing heading "Security verification"',
        ])
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "model.md"
            model.write_text(text, encoding="utf-8")
            code, stdout, _stderr = _run(model)
        self.assertEqual(code, 1)
        self.assertEqual(_parse(stdout)[0]["severity"], "CRITICAL")

    def test_unassigned_owner_is_high_and_cli_exits_zero(self):
        text = "\n".join((
            "## Data flows",
            "## Abuse cases",
            "| Threat | Evidence | Owner/status |",
            "| --- | --- | --- |",
            "| Leak | kept local | Privacy owner unassigned |",
            "| Gap | kept local |  |",
            "| Mention | still unassigned in evidence | Security / open |",
            "## Security verification",
            "",
        ))
        findings = evaluate(["schema/review-feedback.schema.json"], text)
        self.assertEqual([item["severity"] for item in findings], ["HIGH", "HIGH"])
        self.assertEqual(
            [item["message"] for item in findings],
            ["owner is unassigned", "owner is empty"],
        )
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "model.md"
            model.write_text(text, encoding="utf-8")
            code, stdout, stderr = _run(model)
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        parsed = _parse(stdout)
        self.assertTrue(parsed)
        self.assertTrue(all(item["severity"] == "HIGH" for item in parsed))
        self.assertFalse(any(item["severity"] == "CRITICAL" for item in parsed))

    def test_readme_change_yields_no_findings(self):
        self.assertEqual(evaluate(["README.md"], None), [])
        self.assertEqual(evaluate(["README.md"], "not a threat model"), [])
        self.assertEqual(evaluate(["src/pruefstand/feedback_cli.py"], None), [])
        self.assertEqual(evaluate(["webpage/index.html"], None), [])
        self.assertEqual(evaluate([], _DRAFT.read_text(encoding="utf-8")), [])

    def test_structure_only_blank_model_does_not_report_missing_model(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "blank.md"
            model.write_text("", encoding="utf-8")
            code, stdout, stderr = _run(model)
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

    def test_unreadable_model_exits_two(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.md"
            code, stdout, stderr = _run(missing, "web/index.html")
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr.strip(), "unreadable model")

    def test_changed_file_list_missing_abuse_cases_exits_one(self):
        text = "## Data flows\n\n## Security verification\n"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / "model.md"
            model.write_text(text, encoding="utf-8")
            listing = root / "changed.txt"
            listing.write_text("web/index.html\n\n", encoding="utf-8")
            code, stdout, stderr = _run(model, changed_list=listing)
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        parsed = _parse(stdout)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["severity"], "CRITICAL")
        self.assertEqual(parsed[0]["message"], 'missing heading "Abuse cases"')

    def test_changed_file_list_readme_exits_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            listing = Path(directory) / "changed.txt"
            listing.write_text("README.md\n", encoding="utf-8")
            code, stdout, stderr = _run(_DRAFT, changed_list=listing)
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

    def test_comment_only_changed_file_list_stays_structure_only(self):
        with tempfile.TemporaryDirectory() as directory:
            listing = Path(directory) / "changed.txt"
            listing.write_text("# web/index.html\n\n   \n#\n", encoding="utf-8")
            code, stdout, stderr = _run(_DRAFT, changed_list=listing)
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        findings = _parse(stdout)
        self.assertTrue(any(item["message"] == "owner is unassigned" for item in findings))
        self.assertFalse(any(item["severity"] == "CRITICAL" for item in findings))

    def test_unreadable_changed_file_list_exits_two(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.txt"
            code, stdout, stderr = _run(_DRAFT, changed_list=missing)
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr.strip(), "unreadable changed-file list")


def _run(model: Path, *changed: str, changed_list: Path | None = None) -> tuple[int, str, str]:
    argv = ["--model", str(model)]
    for path in changed:
        argv.extend(["--changed-file", path])
    if changed_list is not None:
        argv.extend(["--changed-file-list", str(changed_list)])
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


def _parse(output: str) -> list[dict]:
    if not output.strip():
        return []
    return [json.loads(line) for line in output.splitlines()]


if __name__ == "__main__":
    unittest.main()
