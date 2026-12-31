import contextlib
import io
import json
import tempfile
import unittest
import warnings
from pathlib import Path

from pruefstand.agent import run_command
from pruefstand.agent_cli import main as agent_main
from pruefstand.config import load_settings
from pruefstand.git_providers import MergeRequest
from pruefstand.spec import (
    MAX_CRITERIA, MAX_SPEC_BYTES, SPEC_VERSION, SpecError, load_spec, parse_spec, spec_context_item, summary)

DIFF = """diff --git a/src/pay.py b/src/pay.py
@@ -1,2 +1,4 @@
 def charge(key):
-    return key
+    log.info("charging")
+    return key
"""


def valid_spec(**overrides) -> dict:
    data = {
        "spec_version": SPEC_VERSION,
        "ticket_id": "PAY-12",
        "intent": "Idempotent charge",
        "acceptance_criteria": [
            {"id": "AC-1", "description": "Duplicate keys return 409", "critical": True},
            {"id": "AC-2", "description": "Never log card numbers", "critical": True},
            {"id": "AC-3", "description": "Plain logging is fine", "critical": False},
        ],
        "context_rules": ["security/no-credential-leakage"],
    }
    data.update(overrides)
    return data


class FakeHandler:
    model = "fake"

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def chat(self, system, user):
        self.calls.append((system, user))
        return self.answer


def no_context(query):
    return []


def _mr(diff: str = DIFF) -> MergeRequest:
    return MergeRequest(project="core/pay", commit_sha="abc1234def", diff=diff)


class JsonSpecTestCase(unittest.TestCase):
    """The JSON encoding is deprecated (parse_spec warns). These tests exercise that path on purpose,
    so DeprecationWarning is allowed here only, for the duration of each test."""

    def setUp(self):
        super().setUp()
        catcher = warnings.catch_warnings()
        catcher.__enter__()
        self.addCleanup(catcher.__exit__, None, None, None)
        warnings.simplefilter("ignore", DeprecationWarning)


class ParseSpecTests(JsonSpecTestCase):
    def test_valid_spec_is_parsed(self):
        spec = parse_spec(valid_spec())
        self.assertEqual(spec.ticket_id, "PAY-12")
        self.assertEqual([c.id for c in spec.criteria], ["AC-1", "AC-2", "AC-3"])
        self.assertTrue(spec.criteria[0].critical)
        self.assertFalse(spec.criteria[2].critical)
        self.assertEqual(spec.context_rules, ("security/no-credential-leakage",))

    def test_context_rules_and_critical_are_optional(self):
        data = valid_spec()
        del data["context_rules"]
        for criterion in data["acceptance_criteria"]:
            del criterion["critical"]
        spec = parse_spec(data)
        self.assertEqual(spec.context_rules, ())
        self.assertFalse(any(c.critical for c in spec.criteria))

    def test_rejects_wrong_or_missing_version(self):
        for version in ("factory-spec/v2", None, ""):
            with self.subTest(version=version):
                with self.assertRaises(SpecError):
                    parse_spec(valid_spec(spec_version=version))

    def test_rejects_missing_or_blank_text_fields(self):
        for field in ("ticket_id", "intent"):
            for value in (None, "", "   ", 42):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(SpecError):
                        parse_spec(valid_spec(**{field: value}))

    def test_rejects_empty_criteria_list(self):
        with self.assertRaises(SpecError):
            parse_spec(valid_spec(acceptance_criteria=[]))

    def test_rejects_duplicate_or_invalid_criterion_ids(self):
        duplicate = valid_spec()
        duplicate["acceptance_criteria"][1]["id"] = "AC-1"
        with self.assertRaisesRegex(SpecError, "duplicate"):
            parse_spec(duplicate)
        for bad_id in ("", "AC 1", "../AC", "x" * 41, None):
            with self.subTest(bad_id=bad_id):
                data = valid_spec()
                data["acceptance_criteria"][0]["id"] = bad_id
                with self.assertRaises(SpecError):
                    parse_spec(data)

    def test_rejects_non_boolean_critical_flag(self):
        data = valid_spec()
        data["acceptance_criteria"][0]["critical"] = "yes"
        with self.assertRaises(SpecError):
            parse_spec(data)

    def test_rejects_control_characters_and_oversized_text(self):
        data = valid_spec(intent="line\x00break")
        with self.assertRaises(SpecError):
            parse_spec(data)
        with self.assertRaises(SpecError):
            parse_spec(valid_spec(intent="x" * 2001))

    def test_rejects_too_many_criteria(self):
        criteria = [{"id": f"AC-{i}", "description": "d"} for i in range(MAX_CRITERIA + 1)]
        with self.assertRaises(SpecError):
            parse_spec(valid_spec(acceptance_criteria=criteria))

    def test_rejects_non_object_root(self):
        with self.assertRaises(SpecError):
            parse_spec(["not", "an", "object"])


class LoadSpecTests(JsonSpecTestCase):
    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_loads_valid_file(self):
        path = self.dir / "spec.json"
        path.write_text(json.dumps(valid_spec()), encoding="utf-8")
        self.assertEqual(load_spec(path).ticket_id, "PAY-12")

    def test_rejects_missing_file_invalid_json_and_oversized_file(self):
        with self.assertRaises(SpecError):
            load_spec(self.dir / "missing.json")
        broken = self.dir / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        with self.assertRaises(SpecError):
            load_spec(broken)
        large = self.dir / "large.json"
        large.write_bytes(b" " * (MAX_SPEC_BYTES + 1))
        with self.assertRaisesRegex(SpecError, "exceeds"):
            load_spec(large)

    def test_summary_counts_criteria(self):
        info = summary(parse_spec(valid_spec()))
        self.assertEqual(info["criteria"], 3)
        self.assertEqual(info["critical_criteria"], 2)
        self.assertEqual(info["context_rules"], 1)


class ContextItemTests(JsonSpecTestCase):
    def test_context_item_lists_criteria_as_data(self):
        item = spec_context_item(parse_spec(valid_spec()))
        self.assertEqual(item["source"], f"{SPEC_VERSION} PAY-12")
        self.assertIn("AC-1 [kritisch]: Duplicate keys return 409", item["text"])
        self.assertIn("security/no-credential-leakage", item["text"])


class ReviewWithSpecTests(JsonSpecTestCase):
    def setUp(self):
        super().setUp()
        self.settings = load_settings()
        self.spec = parse_spec(valid_spec())

    def test_without_spec_report_says_criteria_were_not_checked(self):
        result = run_command("review", _mr(), self.settings, None, context_loader=no_context)
        self.assertIn("Spec-Kontext fehlt: Akzeptanzkriterien nicht geprüft", result.markdown)

    def test_spec_without_model_is_reported_as_unchecked(self):
        result = run_command("review", _mr(), self.settings, None, context_loader=no_context,
                             options={"spec": self.spec})
        self.assertIn("Spec PAY-12 vorhanden, aber nicht geprüft", result.markdown)
        self.assertIn("3 Akzeptanzkriterien ungeprüft", result.markdown)

    def test_spec_reaches_model_context_and_is_reported(self):
        handler = FakeHandler({"key_issues": []})
        result = run_command("review", _mr(), self.settings, handler, context_loader=no_context,
                             options={"spec": self.spec})
        _, user = handler.calls[0]
        self.assertIn("AC-2 [kritisch]: Never log card numbers", user)
        self.assertIn("3 Akzeptanzkriterien im Prüfkontext", result.markdown)

    def test_spec_with_secret_blocks_model_call(self):
        data = valid_spec()
        data["acceptance_criteria"][0]["description"] = 'token = "abcdefghijklmnop"'
        handler = FakeHandler({"key_issues": []})
        result = run_command("review", _mr(), self.settings, handler, context_loader=no_context,
                             options={"spec": parse_spec(data)})
        self.assertEqual(handler.calls, [])
        self.assertIn("Mögliche Secrets im Team-Kontext erkannt", result.markdown)
        self.assertNotIn("abcdefghijklmnop", result.markdown)


class AgentCliSpecTests(JsonSpecTestCase):
    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.diff = self.dir / "change.diff"
        self.diff.write_text(DIFF, encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _review(self, spec_path: Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        argv = ["--diff", str(self.diff), "--project", "core/pay", "--commit", "abc1234",
                "--spec", str(spec_path), "review"]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = agent_main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_cli_reviews_with_valid_spec(self):
        spec_path = self.dir / "spec.json"
        spec_path.write_text(json.dumps(valid_spec()), encoding="utf-8")
        code, out, _ = self._review(spec_path)
        self.assertEqual(code, 0)
        self.assertIn("Spec PAY-12 vorhanden, aber nicht geprüft", out)

    def test_cli_rejects_invalid_spec_with_exit_two(self):
        spec_path = self.dir / "spec.json"
        spec_path.write_text(json.dumps(valid_spec(spec_version="factory-spec/v9")), encoding="utf-8")
        code, out, err = self._review(spec_path)
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("spec_version", err)


if __name__ == "__main__":
    unittest.main()
