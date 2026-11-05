import contextlib
import hashlib
import io
import tempfile
import unittest
from pathlib import Path

from pruefstand.spec import SpecError, load_spec, parse_markdown_spec, spec_context_item, summary

BODY = """## Ziel

Doppelte Zahlungen mit gleichem Idempotenz-Schlüssel verhindern.

## Nicht-Ziele

- Keine Änderung an der Rückerstattung
- Keine neue Datenbanktabelle

## Akzeptanzkriterien

### AK-1

- **Gegeben** ein Schlüssel wurde bereits verarbeitet
- **Wenn** derselbe Schlüssel erneut gesendet wird
- **Dann** antwortet der Dienst mit HTTP 409

### AK-2

- **Gegeben** eine Zahlung mit Kartennummer
- **Wenn** sie protokolliert wird
- **Dann** ist die Kartennummer nicht im Log

## Hintergrund

### SpecLab-Metadaten

- Spec-Version-ID: 1
"""


def _frontmatter(extra: str = "") -> str:
    return (
        "---\n"
        "format: factory-spec/v1\n"
        "ref: 'PAY-12'\n"
        "title: 'Idempotenter Charge'\n"
        "version: 3\n"
        "state: approved\n"
        f"{extra}"
        "---\n\n"
    )


def _with_checksum(body: str) -> str:
    # SpecLab hashes everything after the closing '---' line, which includes the blank line before the body.
    digest = "sha256:" + hashlib.sha256(("\n" + body).encode("utf-8")).hexdigest()
    return _frontmatter(f"checksum: {digest}\n") + body


class MarkdownSpecTests(unittest.TestCase):
    def test_parses_speclab_export(self):
        spec = parse_markdown_spec(_frontmatter() + BODY)
        self.assertEqual(spec.ticket_id, "PAY-12")
        self.assertEqual(spec.intent, "Doppelte Zahlungen mit gleichem Idempotenz-Schlüssel verhindern.")
        self.assertEqual([c.id for c in spec.criteria], ["AK-1", "AK-2"])
        self.assertFalse(any(c.critical for c in spec.criteria))
        self.assertEqual(len(spec.non_goals), 2)
        self.assertIn("HTTP 409", spec.criteria[0].description)
        self.assertEqual(summary(spec)["criteria"], 2)
        self.assertEqual(summary(spec)["non_goals"], 2)

    def test_context_item_contains_goals_and_criteria(self):
        item = spec_context_item(parse_markdown_spec(_frontmatter() + BODY))
        self.assertIn("Nicht-Ziele:", item["text"])
        self.assertIn("AK-2:", item["text"])

    def test_valid_checksum_is_accepted(self):
        spec = parse_markdown_spec(_with_checksum(BODY))
        self.assertEqual(len(spec.criteria), 2)

    def test_wrong_checksum_is_rejected(self):
        text = _frontmatter("checksum: sha256:" + "0" * 64 + "\n") + BODY
        with self.assertRaisesRegex(SpecError, "checksum"):
            parse_markdown_spec(text)

    def test_rejects_wrong_format_and_missing_frontmatter_fields(self):
        with self.assertRaisesRegex(SpecError, "format"):
            parse_markdown_spec(_frontmatter().replace("factory-spec/v1", "factory-spec/v2") + BODY)
        with self.assertRaisesRegex(SpecError, "ref"):
            parse_markdown_spec(_frontmatter().replace("ref: 'PAY-12'", "ref: ''") + BODY)
        with self.assertRaisesRegex(SpecError, "version"):
            parse_markdown_spec(_frontmatter().replace("version: 3", "version: 0") + BODY)
        with self.assertRaisesRegex(SpecError, "state"):
            parse_markdown_spec(_frontmatter().replace("state: approved", "state: final") + BODY)

    def test_rejects_missing_closing_frontmatter(self):
        with self.assertRaisesRegex(SpecError, "closing"):
            parse_markdown_spec("---\nformat: factory-spec/v1\nref: 'PAY-12'\n")

    def test_rejects_missing_required_sections(self):
        without_goal = BODY.replace("## Ziel\n\nDoppelte Zahlungen mit gleichem Idempotenz-Schlüssel verhindern.\n\n", "")
        with self.assertRaisesRegex(SpecError, "Ziel"):
            parse_markdown_spec(_frontmatter() + without_goal)
        without_ak = BODY.split("## Akzeptanzkriterien")[0]
        with self.assertRaisesRegex(SpecError, "Akzeptanzkriterien"):
            parse_markdown_spec(_frontmatter() + without_ak)

    def test_rejects_non_consecutive_or_malformed_criteria(self):
        gap = BODY.replace("### AK-2", "### AK-3")
        with self.assertRaisesRegex(SpecError, "consecutive"):
            parse_markdown_spec(_frontmatter() + gap)
        bad_heading = BODY.replace("### AK-2", "### Kriterium 2")
        with self.assertRaisesRegex(SpecError, "AK-1"):
            parse_markdown_spec(_frontmatter() + bad_heading)

    def test_rejects_criterion_with_missing_part(self):
        missing_then = BODY.replace("- **Dann** ist die Kartennummer nicht im Log\n", "")
        with self.assertRaisesRegex(SpecError, "then"):
            parse_markdown_spec(_frontmatter() + missing_then)

    def test_rejects_criterion_without_any_block(self):
        text = _frontmatter() + BODY.split("### AK-1")[0] + "## Hintergrund\n"
        with self.assertRaisesRegex(SpecError, "criterion"):
            parse_markdown_spec(text)

    def test_load_spec_detects_markdown_by_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.md"
            path.write_text(_frontmatter() + BODY, encoding="utf-8")
            self.assertEqual(len(load_spec(path).criteria), 2)

    def test_load_spec_still_reads_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.json"
            path.write_text(
                '{"spec_version": "factory-spec/v1", "ticket_id": "T-1", "intent": "x",'
                ' "acceptance_criteria": [{"id": "AC-1", "description": "y"}]}',
                encoding="utf-8")
            self.assertEqual(load_spec(path).ticket_id, "T-1")

    def test_load_spec_rejects_unknown_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.txt"
            path.write_text("just some text", encoding="utf-8")
            with self.assertRaisesRegex(SpecError, "neither"):
                load_spec(path)

    def test_cli_check_accepts_markdown_spec(self):
        from pruefstand.spec_cli import main as spec_main
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.md"
            path.write_text(_frontmatter() + BODY, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = spec_main(["check", str(path)])
            self.assertEqual(code, 0)
            self.assertIn('"criteria": 2', out.getvalue())


if __name__ == "__main__":
    unittest.main()
