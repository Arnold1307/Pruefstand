import tempfile
import unittest
from pathlib import Path

from pruefstand.arch_check import check_architecture, load_architecture_rules


class ArchitectureCheckTests(unittest.TestCase):
    def setUp(self):
        self.rules = {
            "rules": [
                {
                    "rule_id": "arch-no-db-in-domain",
                    "path_patterns": ["domain/**", "src/domain/**"],
                    "forbidden_imports": ["db", "urllib.request"],
                    "message": "Domain layer must not import database or network transport",
                    "severity": "high",
                }
            ]
        }

    def test_forbidden_import_generates_finding_with_line_and_evidence(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo_root = Path(tmp_dir)
            domain_file = repo_root / "src" / "domain" / "service.py"
            domain_file.parent.mkdir(parents=True)
            domain_file.write_text(
                "import os\n"
                "from urllib.request import urlopen\n\n"
                "def calculate():\n"
                "    return 42\n",
                encoding="utf-8",
            )

            findings = check_architecture([domain_file], self.rules, repo_root=repo_root)

            self.assertEqual(len(findings), 1)
            finding = findings[0]
            self.assertEqual(finding["category"], "architecture")
            self.assertEqual(finding["rule_id"], "arch-no-db-in-domain")
            self.assertEqual(finding["file"], "src/domain/service.py")
            self.assertEqual(finding["line"], 2)
            self.assertIn("from urllib.request import urlopen", finding["evidence"])
            self.assertEqual(finding["severity"], "high")

    def test_allowed_import_yields_no_finding(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo_root = Path(tmp_dir)
            domain_file = repo_root / "src" / "domain" / "entity.py"
            domain_file.parent.mkdir(parents=True)
            domain_file.write_text(
                "import os\n"
                "from dataclasses import dataclass\n\n"
                "@dataclass\n"
                "class User:\n"
                "    id: str\n",
                encoding="utf-8",
            )

            findings = check_architecture([domain_file], self.rules, repo_root=repo_root)
            self.assertEqual(findings, [])

    def test_syntax_error_in_source_is_skipped_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo_root = Path(tmp_dir)
            broken_file = repo_root / "src" / "domain" / "syntax_error.py"
            broken_file.parent.mkdir(parents=True)
            broken_file.write_text(
                "def broken(:\n    pass\n",
                encoding="utf-8",
            )

            findings = check_architecture([broken_file], self.rules, repo_root=repo_root)
            self.assertEqual(findings, [])

    def test_load_architecture_rules_from_toml(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            toml_path = Path(tmp_dir) / "architecture.toml"
            toml_path.write_text(
                'version = 1\n\n'
                '[[rules]]\n'
                'rule_id = "no-network-in-domain"\n'
                'path_patterns = ["src/domain/**"]\n'
                'forbidden_imports = ["http.client"]\n',
                encoding="utf-8",
            )
            loaded = load_architecture_rules(toml_path)
            self.assertEqual(loaded["version"], 1)
            self.assertEqual(len(loaded["rules"]), 1)
            self.assertEqual(loaded["rules"][0]["rule_id"], "no-network-in-domain")
