import json
import os
import tempfile
import unittest
from pathlib import Path

from sdlc_contracts.checksum import digest_of_body

from pruefstand.change_cli import main, parse_diff

_DIFF = """\
diff --git a/src/pruefstand/a.py b/src/pruefstand/a.py
--- a/src/pruefstand/a.py
+++ b/src/pruefstand/a.py
@@ -1,2 +1,3 @@
 x = 1
-y = 2
+y = 3
+z = 4
diff --git a/src/pruefstand/gone.py b/src/pruefstand/gone.py
--- a/src/pruefstand/gone.py
+++ /dev/null
@@ -1 +0,0 @@
-old = 1
"""

_BODY = """\

## Ziel

Ein Ziel.

## Akzeptanzkriterien

### AK-1

- **Gegeben** ein Schlüssel
- **Wenn** er erneut kommt
- **Dann** antwortet der Dienst mit 409
"""

_SPEC = f"""\
---
format: factory-spec/v1
ref: 'PAY-1'
title: 'Test'
version: 1
state: approved
checksum: {digest_of_body(_BODY)}
---
{_BODY}"""


class ParseDiffTests(unittest.TestCase):
    def test_counts_lines_and_skips_deleted_files(self):
        files, additions, deletions = parse_diff(_DIFF)
        self.assertEqual(files, ["src/pruefstand/a.py"])
        self.assertEqual((additions, deletions), (2, 2))


class ChangeCliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.diff = self.dir / "pr.diff"
        self.diff.write_text(_DIFF, encoding="utf-8")
        self.output = self.dir / "change.md"

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, *extra: str) -> int:
        return main(["--diff", str(self.diff), "--output", str(self.output), *extra])

    def test_optional_inputs_missing_are_named_in_the_document(self):
        self.assertEqual(self._run(), 0)
        text = self.output.read_text(encoding="utf-8")
        self.assertIn("Architekturcheck nicht ausgeführt", text)
        self.assertIn("Anforderungsabgleich nicht ausgeführt", text)
        self.assertIn("(+2 / -2)", text)

    def test_arch_findings_and_edges_reach_the_document(self):
        arch = self.dir / "arch.json"
        arch.write_text(json.dumps({
            "findings": [{"rule_id": "r1", "category": "architecture", "severity": "high",
                          "title": "t", "file": "src/pruefstand/a.py", "line": 1,
                          "evidence": "import x", "explanation": "e"}],
            "edges_before": [],
            "edges_after": [["pruefstand.a", "pruefstand.b"]],
            "unchecked": ["src/pruefstand/broken.py"],
        }), encoding="utf-8")
        self.assertEqual(self._run("--arch", str(arch)), 0)
        text = self.output.read_text(encoding="utf-8")
        self.assertIn("**Befunde:** 1", text)
        self.assertIn("hinzugefügt", text)
        self.assertIn("## Nicht geprüfte Dateien", text)
        self.assertIn("src/pruefstand/broken.py", text)

    def test_valid_markdown_spec_is_checked_against_changed_test_files(self):
        spec = self.dir / "base-spec.md"
        spec.write_text(_SPEC, encoding="utf-8")
        self.assertEqual(self._run("--spec", str(spec)), 0)
        text = self.output.read_text(encoding="utf-8")
        self.assertIn("**Akzeptanzkriterien:**", text)
        self.assertNotIn("Anforderungsabgleich nicht ausgeführt", text)

    def test_criterion_covered_only_by_an_untouched_test_is_belegt_and_marked(self):
        # Regression: coverage looked only at changed files, so untouched tests showed as "nicht belegt".
        spec = self.dir / "base-spec.md"
        spec.write_text(_SPEC, encoding="utf-8")
        tests = self.dir / "tests"
        tests.mkdir()
        (tests / "test_old.py").write_text("def test_AK_1_duplicate_returns_409():\n    pass\n", encoding="utf-8")
        previous = Path.cwd()
        try:
            os.chdir(self.dir)
            self.assertEqual(
                main(["--diff", str(self.diff), "--output", str(self.output), "--spec", str(spec),
                      "--tests-dir", "tests"]),
                0,
            )
        finally:
            os.chdir(previous)
        text = self.output.read_text(encoding="utf-8")
        self.assertIn("✅ belegt", text)
        self.assertIn("bestehender Test, nicht im PR geändert", text)

    def test_invalid_spec_is_a_visible_note_not_a_silent_pass(self):
        spec = self.dir / "base-spec.md"
        spec.write_text("---\nformat: wrong\n---\n", encoding="utf-8")
        self.assertEqual(self._run("--spec", str(spec)), 0)
        self.assertIn("Spec ungültig", self.output.read_text(encoding="utf-8"))

    def test_malformed_scan_file_exits_two_and_writes_nothing(self):
        scan = self.dir / "scan.json"
        scan.write_text("{not json", encoding="utf-8")
        self.assertEqual(self._run("--scan", str(scan)), 2)
        self.assertFalse(self.output.exists())

    def test_missing_diff_exits_two(self):
        code = main(["--diff", str(self.dir / "absent.diff"), "--output", str(self.output)])
        self.assertEqual(code, 2)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
