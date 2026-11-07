import json
import tempfile
import unittest
from pathlib import Path

from pruefstand.arch_check import import_edges, module_name
from pruefstand.arch_cli import main


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ImportEdgeTests(unittest.TestCase):
    def test_module_name_drops_src_prefix_and_init(self):
        self.assertEqual(module_name("src/pruefstand/report.py"), "pruefstand.report")
        self.assertEqual(module_name("src/pruefstand/tools/__init__.py"), "pruefstand.tools")

    def test_absolute_and_relative_imports_become_edges(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/pruefstand/a.py", "import pruefstand.b\nfrom . import c\nimport os\n")
            _write(root, "src/pruefstand/b.py", "from .c import thing\n")
            _write(root, "src/pruefstand/c.py", "x = 1\n")
            _write(root, "src/pruefstand/tools/__init__.py", "from ..a import y\n")
            edges, unchecked = import_edges(root, [
                "src/pruefstand/a.py",
                "src/pruefstand/b.py",
                "src/pruefstand/c.py",
                "src/pruefstand/tools/__init__.py",
            ])
            self.assertEqual(unchecked, [])
            self.assertIn(("pruefstand.a", "pruefstand.b"), edges)
            self.assertIn(("pruefstand.a", "pruefstand.c"), edges)
            self.assertIn(("pruefstand.b", "pruefstand.c"), edges)
            self.assertIn(("pruefstand.tools", "pruefstand.a"), edges)
            self.assertFalse(any(target == "os" for _, target in edges))

    def test_unparsable_file_is_reported_as_unchecked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/pruefstand/broken.py", "def (:\n")
            edges, unchecked = import_edges(root, ["src/pruefstand/broken.py"])
            self.assertEqual(edges, set())
            self.assertEqual(unchecked, ["src/pruefstand/broken.py"])

    def test_missing_file_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            edges, unchecked = import_edges(Path(tmp), ["src/pruefstand/new.py"])
            self.assertEqual((edges, unchecked), (set(), []))


class ArchCliTests(unittest.TestCase):
    def test_cli_reports_added_edge_and_forbidden_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            base = tmp_path / "base"
            head = tmp_path / "head"
            _write(base, "src/pruefstand/report.py", "x = 1\n")
            _write(head, "src/pruefstand/report.py", "import urllib.request\nimport pruefstand.agent_cli\n")
            _write(head, "src/pruefstand/agent_cli.py", "y = 2\n")
            rules = tmp_path / "architecture.toml"
            rules.write_text(
                '[[rules]]\n'
                'rule_id = "no-cli-in-core"\n'
                'path_patterns = ["src/pruefstand/report.py"]\n'
                'forbidden_imports = ["pruefstand.agent_cli", "urllib.request"]\n'
                'message = "core must not import cli"\n'
                'severity = "high"\n',
                encoding="utf-8",
            )
            files = tmp_path / "changed.txt"
            files.write_text("src/pruefstand/report.py\nREADME.md\n", encoding="utf-8")
            output = tmp_path / "arch.json"

            code = main([
                "--rules", str(rules), "--base-root", str(base), "--head-root", str(head),
                "--files", str(files), "--output", str(output),
            ])
            self.assertEqual(code, 0)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["edges_before"], [])
            self.assertEqual(report["edges_after"], [["pruefstand.report", "pruefstand.agent_cli"]])
            self.assertEqual(len(report["findings"]), 2)
            self.assertTrue(all(f["category"] == "architecture" for f in report["findings"]))
            self.assertEqual(report["unchecked"], [])

    def test_unreadable_rules_exit_two_without_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            rules = tmp_path / "architecture.toml"
            rules.write_text("[[rules\n", encoding="utf-8")
            files = tmp_path / "changed.txt"
            files.write_text("", encoding="utf-8")
            output = tmp_path / "arch.json"
            code = main([
                "--rules", str(rules), "--base-root", str(tmp_path), "--head-root", str(tmp_path),
                "--files", str(files), "--output", str(output),
            ])
            self.assertEqual(code, 2)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
