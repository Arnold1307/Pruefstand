import unittest

from pruefstand.change_doc import render_change_doc
from pruefstand.spec_coverage import CoverageRow


class ChangeDocTests(unittest.TestCase):
    def test_render_change_doc_is_deterministic(self):
        diff_stats = {
            "files_changed": 2,
            "additions": 45,
            "deletions": 10,
            "files": ["src/service_a.py", "tests/test_service_a.py"],
        }
        edges_before = {("mod_a", "mod_b")}
        edges_after = {("mod_a", "mod_b"), ("mod_a", "mod_c")}
        coverage = [
            CoverageRow(
                ac_id="AC-1",
                status="belegt",
                evidence="tests/test_service_a.py:15",
                description="Input validation",
                critical=True,
            ),
            CoverageRow(
                ac_id="AC-2",
                status="nicht belegt",
                evidence=None,
                description="Rate limiting",
                critical=False,
            ),
        ]
        findings = [
            {
                "rule_id": "sec-no-hardcoded-secret",
                "category": "security",
                "severity": "high",
                "file": "src/service_a.py",
                "line": 42,
                "evidence": "api_key = [REDACTED]",
            }
        ]

        doc1 = render_change_doc(diff_stats, edges_before, edges_after, coverage, findings)
        doc2 = render_change_doc(diff_stats, edges_before, edges_after, coverage, findings)

        self.assertEqual(doc1, doc2)
        self.assertIn("## Zusammenfassung", doc1)
        self.assertIn("## Geänderte Komponenten", doc1)
        self.assertIn("## Test- und Akzeptanzkriterien-Abdeckung", doc1)
        self.assertIn("Namens- und Textabgleich", doc1)
        self.assertIn("## Befunde", doc1)
        self.assertIn("AC-1", doc1)
        self.assertIn("sec-no-hardcoded-secret", doc1)

    def test_markdown_special_characters_in_filenames_escaped(self):
        diff_stats = {
            "files_changed": 2,
            "additions": 5,
            "deletions": 0,
            "files": ["src/my_special*file_[1].py", "src/weird`name.py"],
        }
        coverage = []
        findings = []

        doc = render_change_doc(diff_stats, set(), set(), coverage, findings)

        # Raw unescaped markdown patterns shouldn't break table or formatting
        self.assertIn(r"my\_special\*file\_\[1\].py", doc)
        self.assertIn(r"weird\`name.py", doc)

    def test_render_dependency_diagram_empty_notice(self):
        from pruefstand.change_doc import render_dependency_diagram
        diagram = render_dependency_diagram(set(), set())
        self.assertIn("Keine Änderungen", diagram)
        self.assertNotIn("```mermaid", diagram)

    def test_render_dependency_diagram_syntax_safe_nodes(self):
        from pruefstand.change_doc import render_dependency_diagram
        before = {("legacy-pkg", "old-dep[v1]")}
        after = {("legacy-pkg", "new-dep/service")}

        diagram = render_dependency_diagram(before, after)
        self.assertIn("```mermaid", diagram)
        self.assertIn("flowchart LR", diagram)
        # Node labels must be safely quoted, ids must not contain raw -, [, ] or /
        self.assertIn('["legacy-pkg"]', diagram)
        self.assertIn('["old-dep[v1]"]', diagram)
        self.assertIn('["new-dep/service"]', diagram)
        # Check that edges exist
        self.assertIn("-->", diagram)
