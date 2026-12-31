import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from pruefstand.events import build_review_completed_event
from pruefstand.release_evidence import EvidenceError, add_entry, main, review_entry
from pruefstand.spec import Criterion, Spec
from pruefstand.spec_coverage import coverage

SHA = "a" * 40


def report(*severities: str) -> dict:
    return {"schema_version": 2, "project": "team/app", "commit_sha": SHA, "rule_version": "r1", "findings": [
        {"id": f"F-{i}", "rule_id": "r", "file": "a.py", "line": 1, "category": "bug", "severity": severity,
         "confidence": 0.5, "title": "t", "explanation": "e", "evidence": "b", "status": "open"}
        for i, severity in enumerate(severities)]}


def spec(*ids: str) -> Spec:
    return Spec("SPEC-21", "Ziel", tuple(Criterion(i, "Text", False) for i in ids))


class CoverageRulesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, path: str, text: str) -> str:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return path

    def status(self, *files: str, ids=("AK-1",)):
        return [(row.status, row.qualified) for row in coverage(spec(*ids), list(files), self.root)]

    def test_spec_and_production_code_are_no_test_evidence(self):
        files = [self.write("specs/spec-21.md", "### AK-1\n"), self.write("src/a.py", "# AK-1\n")]
        self.assertEqual(self.status(*files), [("nicht belegt", False)])

    def test_java_and_typescript_tests_count(self):
        for path in ("src/test/java/de/x/CheckoutTest.java", "src/checkout.test.ts", "web/__tests__/a.tsx",
                     "pkg/checkout_test.go"):
            with self.subTest(path):
                self.assertEqual(self.status(self.write(path, "// SPEC-21#AK-1\n")), [("belegt", True)])

    def test_criterion_of_another_spec_does_not_count(self):
        self.assertEqual(self.status(self.write("tests/test_a.py", "# SPEC-5#AK-1\n")), [("nicht belegt", False)])

    def test_similar_ids_are_not_confused(self):
        path = self.write("tests/test_a.py", "# SPEC-21#AK-10\n")
        self.assertEqual(self.status(path, ids=("AK-1", "AK-10")), [("nicht belegt", False), ("belegt", True)])

    def test_qualified_reference_wins_over_an_earlier_bare_one(self):
        bare = self.write("tests/test_a.py", "# AK-1\n")
        full = self.write("tests/test_b.py", "# SPEC-21#AK-1\n")
        self.assertEqual(self.status(bare), [("belegt", False)])
        self.assertEqual(self.status(bare, full), [("belegt", True)])


class ReviewEntryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_entry_matches_the_event_hash_and_counts(self):
        data = report("high", "low", "low", "info")
        entry = review_entry(data)
        event = build_review_completed_event(data)["payload"]
        self.assertEqual(entry["hash"], "sha256:" + event["report_sha256"])
        self.assertEqual(entry["findings"], {"critical": 0, "high": 1, "medium": 0, "low": 2})

    def test_bare_reference_is_not_reported_as_covered(self):
        path = self.root / "tests" / "test_a.py"
        path.parent.mkdir()
        path.write_text("# AK-1\n", encoding="utf-8")
        rows = coverage(spec("AK-1"), [path], self.root)
        self.assertEqual(review_entry(report(), rows)["criterion_coverage"],
                         [{"criterion_id": "AK-1", "status": "not_covered"}])

    def test_entry_fits_the_shared_evidence_schema(self):
        path = Path(__file__).resolve().parents[2] / "sdlc-contracts/schemas/sdlc-evidence-v1.schema.json"
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema fehlt")
        if not path.is_file():
            self.skipTest("sdlc-contracts liegt nicht als Geschwister-Repo vor")
        schema = json.loads(path.read_text(encoding="utf-8"))
        part = schema["properties"]["changes"]["items"]["properties"]["review_report"]
        jsonschema.validate(review_entry(report("critical")), {**part, "$defs": schema["$defs"]})

    def test_existing_entry_is_never_silently_replaced(self):
        first = add_entry({}, SHA, review_entry(report()))
        self.assertEqual(add_entry(first, SHA, review_entry(report())), first)
        with self.assertRaises(EvidenceError):
            add_entry(first, SHA, review_entry(report("high")))

    def test_short_commit_is_rejected(self):
        with self.assertRaises(EvidenceError):
            add_entry({}, "abc1234", review_entry(report()))

    def run_cli(self, *args: str) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            return main([str(a) for a in args]), err.getvalue()

    def test_cli_adds_and_collects(self):
        source, one, two, out = (self.root / n for n in ("r.json", "1.json", "2.json", "all.json"))
        source.write_text(json.dumps(report("low")), encoding="utf-8")
        self.assertEqual(self.run_cli("add", "--report", source, "--merge-commit", SHA, "--reviews", one)[0], 0)
        code, err = self.run_cli("add", "--report", source, "--merge-commit", "b" * 40, "--reviews", two)
        self.assertEqual(code, 0)
        self.assertIn("anderen Commit", err)
        self.assertEqual(self.run_cli("collect", "--output", out, one, two)[0], 0)
        self.assertEqual(sorted(json.loads(out.read_text(encoding="utf-8"))), [SHA, "b" * 40])

    def test_cli_rejects_broken_input_without_writing(self):
        source, out = self.root / "r.json", self.root / "all.json"
        source.write_text("{}", encoding="utf-8")
        self.assertEqual(self.run_cli("add", "--report", source, "--merge-commit", SHA, "--reviews", out)[0], 2)
        self.assertEqual(self.run_cli("collect", "--output", out, source, self.root / "fehlt.json")[0], 2)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
