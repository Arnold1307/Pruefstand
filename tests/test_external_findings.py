import json
import tempfile
import unittest
from pathlib import Path


class ExternalFindingsTests(unittest.TestCase):
    def test_gitleaks_sarif_normalized_and_secret_redacted(self):
        from pruefstand.external_findings import normalize_sarif

        synthetic_token = "ghp_syntheticSecretToken9876543210ABCDEF"
        gitleaks_sarif = {
            "version": "2.1.0",
            "$schema": "https://schemastore.azurewebsites.net/schemas/json/sarif-2.1.0-rtm.5.json",
            "runs": [
                {
                    "tool": {
                        "driver": {
                            "name": "gitleaks",
                            "rules": [
                                {
                                    "id": "github-pat",
                                    "name": "GitHub Personal Access Token",
                                    "shortDescription": {"text": "GitHub PAT detected"},
                                }
                            ],
                        }
                    },
                    "results": [
                        {
                            "ruleId": "github-pat",
                            "message": {
                                "text": f"github-pat detected secret: {synthetic_token}",
                            },
                            "locations": [
                                {
                                    "physicalLocation": {
                                        "artifactLocation": {
                                            "uri": "src/auth/client.py",
                                        },
                                        "region": {
                                            "startLine": 25,
                                            "snippet": {
                                                "text": f"token = '{synthetic_token}'",
                                            },
                                        },
                                    }
                                }
                            ],
                        }
                    ],
                }
            ],
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            sarif_file = Path(tmpdir) / "gitleaks.sarif"
            sarif_file.write_text(json.dumps(gitleaks_sarif), encoding="utf-8")

            findings = normalize_sarif(sarif_file)
            self.assertEqual(len(findings), 1)
            finding = findings[0]
            self.assertEqual(finding["rule_id"], "github-pat")
            self.assertEqual(finding["file"], "src/auth/client.py")
            self.assertEqual(finding["line"], 25)
            self.assertEqual(finding["category"], "security")

            # Review-Fokus 2: Secret-Text darf unter keinen Umständen im Ergebnis vorkommen
            serialized = json.dumps(findings)
            self.assertNotIn(synthetic_token, serialized)

    def test_sarif_without_line_number_sets_none(self):
        from pruefstand.external_findings import normalize_sarif

        sarif_data = {
            "version": "2.1.0",
            "runs": [
                {
                    "tool": {"driver": {"name": "generic-scanner"}},
                    "results": [
                        {
                            "ruleId": "SEC001",
                            "message": {"text": "General finding"},
                            "locations": [
                                {
                                    "physicalLocation": {
                                        "artifactLocation": {"uri": "README.md"}
                                    }
                                }
                            ],
                        }
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            sarif_file = Path(tmpdir) / "test.sarif"
            sarif_file.write_text(json.dumps(sarif_data), encoding="utf-8")

            findings = normalize_sarif(sarif_file)
            self.assertEqual(len(findings), 1)
            self.assertIsNone(findings[0]["line"])

    def test_empty_or_missing_results(self):
        from pruefstand.external_findings import normalize_sarif

        with tempfile.TemporaryDirectory() as tmpdir:
            sarif_file = Path(tmpdir) / "empty.sarif"
            sarif_file.write_text(json.dumps({"version": "2.1.0", "runs": []}), encoding="utf-8")

            findings = normalize_sarif(sarif_file)
            self.assertEqual(findings, [])
