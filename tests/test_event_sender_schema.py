"""WS-25 T6 / AK-3: the Prüfstand event senders must match the sdlc-contracts schemas.

The envelopes are produced by the real builders in ``pruefstand.events``. Each one is
validated against the envelope schema and against the payload schema for its event type.
A field the schema does not know must fail the test and name the event type and the field.
"""

import copy
import importlib.resources
import json
import unittest

import jsonschema
from jsonschema import Draft202012Validator

from pruefstand.events import (
    build_review_completed_event,
    build_review_failed_event,
    build_review_started_event,
)

RUN_ID = "0b6f3c1e-2d4a-4b8e-9f10-6a7c8d9e0f12"
REPORT = {
    "schema_version": 2,
    "project": "core/billing",
    "commit_sha": "0123456789abcdef",
    "rule_version": "v1.2",
    "findings": [
        {
            "id": "f-1",
            "rule_id": "SEC-001",
            "file": "src/auth.py",
            "line": 42,
            "category": "security",
            "severity": "high",
            "confidence": 0.9,
            "title": "Insecure token",
            "explanation": "Random token generator used",
            "evidence": "token = random()",
            "status": "open",
        }
    ],
}


def _package_schema(name: str) -> dict:
    text = (importlib.resources.files("sdlc_contracts") / "schemas" / name).read_text(encoding="utf-8")
    return json.loads(text)


ENVELOPE_SCHEMA = _package_schema("sdlc-event-v1.schema.json")
PAYLOAD_SCHEMAS = {
    "review.completed": _package_schema("payloads/review-completed.payload.schema.json"),
    "review.started": _package_schema("payloads/review-started.payload.schema.json"),
    "review.failed": _package_schema("payloads/review-failed.payload.schema.json"),
}


def validate_sender_event(event: dict) -> None:
    """Raise AssertionError naming the event type and the offending field, if any."""
    event_type = event["event_type"]
    for label, schema in (("envelope", ENVELOPE_SCHEMA), (f"payload of {event_type}", PAYLOAD_SCHEMAS[event_type])):
        target = event if label == "envelope" else event["payload"]
        validator = Draft202012Validator(schema)
        errors = sorted(validator.iter_errors(target), key=lambda e: list(e.path))
        if errors:
            location = ".".join(str(part) for part in errors[0].path) or "<root>"
            raise AssertionError(f"{event_type}: {label} field '{location}': {errors[0].message}")


class SenderEventSchemaTests(unittest.TestCase):
    def test_review_completed_matches_envelope_and_payload_schema(self):
        event = build_review_completed_event(REPORT, run_id=RUN_ID, task_ref="TASK-1", merge_commit="abc1234")
        validate_sender_event(event)

    def test_review_completed_without_optional_refs_matches_schema(self):
        event = build_review_completed_event(REPORT, run_id=RUN_ID)
        self.assertNotIn("task_ref", event["payload"])
        validate_sender_event(event)

    def test_review_started_matches_envelope_and_payload_schema(self):
        validate_sender_event(build_review_started_event(RUN_ID))

    def test_review_failed_matches_envelope_and_payload_schema(self):
        validate_sender_event(build_review_failed_event(RUN_ID, "REPORT_INVALID"))

    def test_unknown_payload_field_fails_and_names_event_type_and_field(self):
        event = copy.deepcopy(build_review_completed_event(REPORT, run_id=RUN_ID))
        event["payload"]["findings_text"] = "must never leave the runner"

        with self.assertRaises(AssertionError) as caught:
            validate_sender_event(event)

        message = str(caught.exception)
        self.assertIn("review.completed", message)
        self.assertIn("findings_text", message)

    def test_unknown_envelope_field_fails_and_names_field(self):
        event = copy.deepcopy(build_review_started_event(RUN_ID))
        event["extra"] = True

        with self.assertRaises(AssertionError) as caught:
            validate_sender_event(event)

        self.assertIn("review.started", str(caught.exception))
        self.assertIn("extra", str(caught.exception))

    def test_schema_validation_helper_really_rejects_bad_payload(self):
        event = build_review_started_event(RUN_ID)
        event["payload"]["run_id"] = 42
        with self.assertRaises(jsonschema.ValidationError):
            Draft202012Validator(PAYLOAD_SCHEMAS["review.started"]).validate(event["payload"])


if __name__ == "__main__":
    unittest.main()
