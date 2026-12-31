import importlib.resources
import json
import unittest
from pathlib import Path

from pruefstand.report import CATEGORIES, SEVERITIES, STATUSES, validate_report


ROOT = Path(__file__).resolve().parents[1]


def package_schema(name: str) -> dict:
    """Schemas are owned by sdlc-contracts and shipped inside the package."""
    text = (importlib.resources.files("sdlc_contracts") / "schemas" / name).read_text(encoding="utf-8")
    return json.loads(text)


class JsonSchemaContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = package_schema("report.schema.json")
        cls.feedback_schema = package_schema("review-feedback.schema.json")
        cls.sample = json.loads((ROOT / "examples" / "sample-report.json").read_text(encoding="utf-8"))

    def test_top_level_schema_is_strict_version_two(self):
        schema = self.schema
        self.assertEqual(schema["properties"]["schema_version"], {"type": "integer", "const": 2})
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(set(schema["required"]), set(schema["properties"]))

    def test_finding_required_fields_match_schema_properties(self):
        finding = self.schema["properties"]["findings"]["items"]
        self.assertFalse(finding["additionalProperties"])
        self.assertEqual(set(finding["required"]), set(finding["properties"]))

    def test_classification_enums_match_validator(self):
        finding = self.schema["properties"]["findings"]["items"]["properties"]
        self.assertEqual(set(finding["category"]["enum"]), CATEGORIES)
        self.assertEqual(set(finding["severity"]["enum"]), SEVERITIES)
        self.assertEqual(set(finding["status"]["enum"]), STATUSES)

    def test_sample_report_matches_validator_and_schema_version(self):
        self.assertEqual(self.sample["schema_version"], 2)
        self.assertEqual(validate_report(self.sample), self.sample)

    def test_local_feedback_schema_requires_a_versioned_source_and_decisions(self):
        schema = self.feedback_schema
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(schema["properties"]["feedback_version"], {"type": "integer", "const": 1})
        review = schema["properties"]["reviews"]["items"]
        self.assertEqual(set(review["properties"]["decision"]["enum"]), {"helpful", "false_positive", "unclear"})
        self.assertIn("if", review["allOf"][0])


if __name__ == "__main__":
    unittest.main()
