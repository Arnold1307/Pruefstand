import contextlib
import importlib.resources
import io
import os
import tempfile
import unittest
from pathlib import Path

from sdlc_contracts.checksum import digest_of_body

from pruefstand.spec import SpecError, load_spec, parse_markdown_spec, parse_spec, spec_context_item, summary

ROOT = Path(__file__).resolve().parents[1]


def _resolve_fixture_dir() -> Path:
    env_dir = os.environ.get("SDLC_CONTRACTS_FIXTURES")
    if env_dir:
        return Path(env_dir)
    sibling = ROOT.parent / "sdlc-contracts" / "fixtures" / "factory-spec"
    if sibling.is_dir():
        return sibling
    packaged = Path(str(importlib.resources.files("sdlc_contracts").joinpath("fixtures", "factory-spec")))
    if packaged.is_dir():
        return packaged
    return sibling


FIXTURE_DIR = _resolve_fixture_dir()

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


def _fixture(*parts: str) -> Path:
    path = FIXTURE_DIR.joinpath(*parts)
    if not path.is_file():
        raise AssertionError(
            f"sdlc-contracts-Fixture fehlt: {path} (SDLC_CONTRACTS_FIXTURES setzen oder Standardpfad prüfen)")
    return path


def _document(body: str = BODY, *, fields: dict[str, str] | None = None,
              with_checksum: bool = True, checksum: str | None = None) -> str:
    """Build a factory-spec/v1 document. The checksum covers the body after the closing '---' line,
    which starts with the blank line that separates frontmatter and body."""
    values = {"format": "factory-spec/v1", "ref": "'PAY-12'", "title": "'Idempotenter Charge'",
              "version": "3", "state": "approved"}
    values.update(fields or {})
    lines = [f"{key}: {value}" for key, value in values.items()]
    if with_checksum:
        lines.append(f"checksum: {checksum or digest_of_body('\n' + body)}")
    return "---\n" + "\n".join(lines) + "\n---\n\n" + body


class MarkdownSpecTests(unittest.TestCase):
    def test_parses_speclab_export(self):
        spec = parse_markdown_spec(_document())
        self.assertEqual(spec.ticket_id, "PAY-12")
        self.assertEqual(spec.intent, "Doppelte Zahlungen mit gleichem Idempotenz-Schlüssel verhindern.")
        self.assertEqual([c.id for c in spec.criteria], ["AK-1", "AK-2"])
        self.assertFalse(any(c.critical for c in spec.criteria))
        self.assertEqual(len(spec.non_goals), 2)
        self.assertEqual(
            spec.criteria[0].description,
            "Gegeben ein Schlüssel wurde bereits verarbeitet; wenn derselbe Schlüssel erneut gesendet wird; "
            "dann antwortet der Dienst mit HTTP 409")
        self.assertEqual(summary(spec)["criteria"], 2)
        self.assertEqual(summary(spec)["non_goals"], 2)

    def test_context_item_contains_goals_and_criteria(self):
        item = spec_context_item(parse_markdown_spec(_document()))
        self.assertIn("Nicht-Ziele:", item["text"])
        self.assertIn("AK-2:", item["text"])

    def test_valid_checksum_is_accepted(self):
        spec = parse_markdown_spec(_document())
        self.assertEqual(len(spec.criteria), 2)

    def test_wrong_checksum_is_rejected(self):
        with self.assertRaisesRegex(SpecError, "CHECKSUM_MISMATCH"):
            parse_markdown_spec(_document(checksum="sha256:" + "0" * 64))

    def test_missing_checksum_is_rejected(self):
        with self.assertRaisesRegex(SpecError, "MISSING_CHECKSUM"):
            parse_markdown_spec(_document(with_checksum=False))

    def test_markdown_uses_shared_parser_codes(self):
        text = _fixture("invalid", "body-modified.md").read_text(encoding="utf-8")
        with self.assertRaises(SpecError) as context:
            parse_markdown_spec(text)
        self.assertIn("CHECKSUM_MISMATCH", str(context.exception))

    def test_critical_line_sets_critical(self):
        # speclab-export-full.md carries "- **Kritisch** ja" in AK-1 and no such line in AK-2.
        text = _fixture("valid", "speclab-export-full.md").read_text(encoding="utf-8")
        spec = parse_markdown_spec(text)
        self.assertIs(spec.criteria[0].critical, True)
        self.assertIs(spec.criteria[1].critical, False)

    def test_ticket_plan_preserves_review_goal_and_criteria(self):
        text = _fixture("valid", "ticket-plan-two-items.md").read_text(encoding="utf-8")

        spec = parse_markdown_spec(text)

        self.assertEqual(spec.ticket_id, "SPEC-17")
        self.assertEqual(spec.intent, "Nutzer können ihr Passwort per E-Mail-Link zurücksetzen.")
        self.assertEqual([criterion.id for criterion in spec.criteria], ["AK-1", "AK-2"])
        self.assertIn("innerhalb von 5 Minuten einen Link", spec.criteria[0].description)
        self.assertIn("keinen Formularzugriff", spec.criteria[1].description)

    def test_invalid_ticket_plans_are_rejected_before_review(self):
        for fixture in ("ticket-plan-unknown-ak.md", "ticket-plan-cycle.md"):
            with self.subTest(fixture=fixture):
                text = _fixture("invalid", fixture).read_text(encoding="utf-8")
                with self.assertRaisesRegex(SpecError, "TICKET_PLAN_INVALID"):
                    parse_markdown_spec(text)

    def test_draft_is_rejected_as_not_approved(self):
        with self.assertRaisesRegex(SpecError, "NOT_APPROVED"):
            parse_markdown_spec(_document(fields={"state": "draft"}))

    def test_rejects_wrong_format_and_missing_frontmatter_fields(self):
        with self.assertRaisesRegex(SpecError, "UNSUPPORTED_FORMAT"):
            parse_markdown_spec(_document(fields={"format": "factory-spec/v2"}))
        with self.assertRaisesRegex(SpecError, "MISSING_FIELD: ref"):
            parse_markdown_spec(_document(fields={"ref": "''"}))
        with self.assertRaisesRegex(SpecError, "MISSING_FIELD: version"):
            parse_markdown_spec(_document(fields={"version": "0"}))
        with self.assertRaisesRegex(SpecError, "MISSING_FIELD: state"):
            parse_markdown_spec(_document(fields={"state": "final"}))

    def test_rejects_missing_closing_frontmatter(self):
        with self.assertRaisesRegex(SpecError, "MISSING_FRONTMATTER"):
            parse_markdown_spec("---\nformat: factory-spec/v1\nref: 'PAY-12'\n")

    def test_rejects_missing_required_sections(self):
        without_goal = BODY.replace("## Ziel\n\nDoppelte Zahlungen mit gleichem Idempotenz-Schlüssel verhindern.\n\n", "")
        with self.assertRaisesRegex(SpecError, "MISSING_GOAL"):
            parse_markdown_spec(_document(without_goal))
        without_ak = BODY.split("## Akzeptanzkriterien")[0]
        with self.assertRaisesRegex(SpecError, "MISSING_CRITERIA"):
            parse_markdown_spec(_document(without_ak))

    def test_rejects_duplicate_criterion_ids(self):
        with self.assertRaisesRegex(SpecError, "DUPLICATE_CRITERION"):
            parse_markdown_spec(_document(BODY.replace("### AK-2", "### AK-1")))

    def test_rejects_criterion_with_missing_part(self):
        missing_then = BODY.replace("- **Dann** ist die Kartennummer nicht im Log\n", "")
        with self.assertRaisesRegex(SpecError, "INCOMPLETE_CRITERION"):
            parse_markdown_spec(_document(missing_then))

    def test_rejects_criteria_section_without_any_block(self):
        body = BODY.split("### AK-1")[0] + "## Hintergrund\n"
        with self.assertRaisesRegex(SpecError, "MISSING_CRITERIA"):
            parse_markdown_spec(_document(body))

    def test_load_spec_detects_markdown_by_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.md"
            path.write_text(_document(), encoding="utf-8")
            self.assertEqual(len(load_spec(path).criteria), 2)

    def test_cli_check_accepts_markdown_spec(self):
        from pruefstand.spec_cli import main as spec_main
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.md"
            path.write_text(_document(), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = spec_main(["check", str(path)])
            self.assertEqual(code, 0)
            self.assertIn('"criteria": 2', out.getvalue())


class JsonDeprecationTests(unittest.TestCase):
    JSON_SPEC = {
        "spec_version": "factory-spec/v1", "ticket_id": "T-1", "intent": "x",
        "acceptance_criteria": [{"id": "AC-1", "description": "y"}],
    }

    def test_json_spec_warns_deprecated(self):
        with self.assertWarns(DeprecationWarning):
            spec = parse_spec(self.JSON_SPEC)
        self.assertEqual(spec.ticket_id, "T-1")

    def test_load_spec_still_reads_json_with_deprecation_warning(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.json"
            path.write_text(json.dumps(self.JSON_SPEC), encoding="utf-8")
            with self.assertWarns(DeprecationWarning):
                self.assertEqual(load_spec(path).ticket_id, "T-1")

    def test_load_spec_rejects_unknown_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.txt"
            path.write_text("just some text", encoding="utf-8")
            with self.assertRaisesRegex(SpecError, "neither"):
                load_spec(path)


if __name__ == "__main__":
    unittest.main()
