import contextlib
import json
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from pruefstand.feedback import FeedbackError, validate_feedback
from pruefstand.feedback_cli import main as feedback_main


def sample_feedback():
    return {
        "feedback_version": 1,
        "source": {"project": " team/repo ", "commit_sha": "ABCDEF012345"},
        "created_at": "2026-10-27T10:15:30.000Z",
        "reviews": [
            {"finding_id": " F-1 ", "decision": "false_positive", "rationale": " Not reproducible. "},
            {"finding_id": "F-2", "decision": "helpful", "rationale": " "},
        ],
    }


class FeedbackValidationTests(unittest.TestCase):
    def test_normalizes_valid_feedback(self):
        result = validate_feedback(sample_feedback())
        self.assertEqual(result["source"]["project"], "team/repo")
        self.assertEqual(result["source"]["commit_sha"], "abcdef012345")
        self.assertEqual(result["reviews"][0]["finding_id"], "F-1")
        self.assertEqual(result["reviews"][0]["rationale"], "Not reproducible.")
        self.assertEqual(result["reviews"][1]["rationale"], "")

    def test_requires_rationale_for_false_positive_and_unclear(self):
        for decision in ("false_positive", "unclear"):
            with self.subTest(decision=decision):
                value = sample_feedback()
                value["reviews"][0]["decision"] = decision
                value["reviews"][0]["rationale"] = "  "
                with self.assertRaisesRegex(FeedbackError, "rationale is required"):
                    validate_feedback(value)

    def test_rejects_duplicate_ids_unknown_fields_and_invalid_timestamp(self):
        value = sample_feedback()
        value["reviews"][1]["finding_id"] = "F-1"
        with self.assertRaisesRegex(FeedbackError, "duplicate finding_id"):
            validate_feedback(value)

        value = sample_feedback()
        value["unexpected"] = True
        with self.assertRaisesRegex(FeedbackError, "unknown fields"):
            validate_feedback(value)

        value = sample_feedback()
        value["created_at"] = "2026-10-27T10:15:30"
        with self.assertRaisesRegex(FeedbackError, "timezone"):
            validate_feedback(value)

    def test_rejects_invalid_version_and_commit_sha(self):
        for version in (True, 1.0, "1"):
            with self.subTest(version=version):
                value = sample_feedback()
                value["feedback_version"] = version
                with self.assertRaisesRegex(FeedbackError, "feedback_version"):
                    validate_feedback(value)

        value = sample_feedback()
        value["source"]["commit_sha"] = "not-a-sha"
        with self.assertRaisesRegex(FeedbackError, "commit_sha"):
            validate_feedback(value)

    def test_rejects_unsupported_decisions_and_overlong_rationale(self):
        value = sample_feedback()
        value["reviews"][1]["decision"] = "dismissed"
        with self.assertRaisesRegex(FeedbackError, "decision is not supported"):
            validate_feedback(value)

        value = sample_feedback()
        value["reviews"][1]["rationale"] = "x" * 2_001
        with self.assertRaisesRegex(FeedbackError, "exceeds 2000"):
            validate_feedback(value)

    def test_cli_prints_normalized_json_and_returns_error_for_invalid_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "feedback.json"
            path.write_text(json.dumps(sample_feedback()), encoding="utf-8")
            output = StringIO()
            with patch("sys.argv", ["pruefstand-feedback", str(path)]), contextlib.redirect_stdout(output):
                self.assertEqual(feedback_main(), 0)
            self.assertEqual(json.loads(output.getvalue())["source"]["commit_sha"], "abcdef012345")

            path.write_text("{}", encoding="utf-8")
            errors = StringIO()
            with patch("sys.argv", ["pruefstand-feedback", str(path)]), contextlib.redirect_stderr(errors):
                self.assertEqual(feedback_main(), 2)
            self.assertIn("pruefstand-feedback", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
