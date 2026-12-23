import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class DocumentIndex(HTMLParser):
    def __init__(self):
        super().__init__()
        self.attributes = []
        self.ids = []
        self.headings = []
        self.current_heading = None
        self.main_count = 0
        self.live_regions = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.attributes.append((tag, attrs))
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "h1":
            self.current_heading = []
        if tag == "main":
            self.main_count += 1
        if attrs.get("aria-live") == "polite" or attrs.get("role") == "status":
            self.live_regions += 1

    def handle_endtag(self, tag):
        if tag == "h1" and self.current_heading is not None:
            self.headings.append("".join(self.current_heading).strip())
            self.current_heading = None

    def handle_data(self, data):
        if self.current_heading is not None:
            self.current_heading.append(data)


class FrontendContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        cls.css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
        cls.js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        cls.document = DocumentIndex()
        cls.document.feed(cls.html)

    def test_document_has_language_title_main_heading_and_live_status(self):
        html_attrs = next(attrs for tag, attrs in self.document.attributes if tag == "html")
        title_match = re.search(r"<title>(.*?)</title>", self.html, re.IGNORECASE | re.DOTALL)
        self.assertEqual(html_attrs.get("lang"), "de")
        self.assertIsNotNone(title_match)
        self.assertEqual(self.document.main_count, 1)
        self.assertEqual(len(self.document.headings), 1)
        self.assertGreater(self.document.live_regions, 0)

    def test_dom_ids_are_unique_and_filter_has_a_label(self):
        self.assertEqual(len(self.document.ids), len(set(self.document.ids)))
        label_targets = {attrs.get("for") for tag, attrs in self.document.attributes if tag == "label"}
        self.assertIn("severity-filter", label_targets)
        self.assertIn("category-filter", label_targets)
        self.assertIn("finding-search", label_targets)
        self.assertIn("choose-file", self.document.ids)
        self.assertIn("report-file", self.document.ids)

    def test_skip_link_targets_focusable_main_content(self):
        skip_link = next(attrs for tag, attrs in self.document.attributes if tag == "a" and "skip-link" in attrs.get("class", ""))
        main = next(attrs for tag, attrs in self.document.attributes if tag == "main")
        self.assertEqual(skip_link.get("href"), f"#{main.get('id')}")
        self.assertEqual(main.get("tabindex"), "-1")
        self.assertIn(".skip-link:focus", self.css)
        self.assertIn("main:focus{outline:none}", self.css)

    def test_filter_result_count_is_announced(self):
        result_count = next(attrs for tag, attrs in self.document.attributes if attrs.get("id") == "result-count")
        self.assertEqual(result_count.get("aria-live"), "polite")
        self.assertEqual(result_count.get("aria-atomic"), "true")
        self.assertIn('$("category-filter").addEventListener("change"', self.js)
        self.assertIn('$("finding-search").addEventListener("input"', self.js)
        self.assertIn('severityOrder = { critical: 0, high: 1, medium: 2, low: 3, info: 4 }', self.js)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for the JavaScript behavior test")
    def test_filter_reset_restores_findings_and_focus(self):
        setup = """
const elements = new Map();
function element() {
  return { hidden: false, value: "", textContent: "", dataset: {}, events: {},
    addEventListener(name, fn) { this.events[name] = fn; },
    replaceChildren(...children) { this.children = children; },
    append() {}, focus() { this.focused = true; } };
}
global.document = {
  getElementById(id) { if (!elements.has(id)) elements.set(id, element()); return elements.get(id); },
  createElement() { return element(); }
};
global.window = { addEventListener() {} };
global.Option = function () {};
"""
        checks = """
currentReport = { findings: [{ id: "1", status: "open", severity: "high", category: "bug",
  title: "Test", explanation: "Beispiel", file: "a", rule_id: "r", line: 1, confidence: 0.8, evidence: "" }] };
$("severity-filter").value = "all";
$("category-filter").value = "all";
$("finding-search").value = "nicht vorhanden";
drawFindings();
if ($("empty-findings").hidden || $("reset-filters").hidden) throw new Error("Missing reset");
$("reset-filters").events.click();
if ($("result-count").textContent !== "1" || !$("empty-findings").hidden ||
    $("finding-search").value !== "" || !$("finding-search").focused) throw new Error("Reset failed");
currentReport.findings = [];
drawFindings();
if (!$("reset-filters").hidden || !$("empty-findings-message").textContent.includes("keine offenen"))
  throw new Error("Empty report must not suggest resetting filters");
"""
        subprocess.run(["node", "-e", setup + self.js + checks], check=True, capture_output=True, text=True)

    def test_sample_data_is_marked_and_privacy_copy_is_page_scoped(self):
        sample_notice = next(attrs for tag, attrs in self.document.attributes if attrs.get("id") == "sample-notice")
        self.assertIn("hidden", sample_notice)
        self.assertIn("Fiktive Beispieldaten", self.html)
        self.assertIn("Diese Browserseite verarbeitet den geladenen Bericht lokal", self.html)
        self.assertIn("Konfiguration des separaten Prüfablaufs", self.html)
        self.assertIn("CODE-PRÜFUNG", self.html)
        self.assertIn("AKTUELLER PRÜFLAUF", self.html)
        self.assertIn('id="export-feedback"', self.html)
        self.assertIn('id="feedback-message"', self.html)
        self.assertIn("Rückmeldung als JSON speichern", self.html)
        self.assertIn('feedback_version: 1', self.js)
        self.assertIn('URL.createObjectURL(new Blob', self.js)
        self.assertIn("false_positive", self.js)

    def test_frontend_report_validation_matches_backend_text_limits(self):
        self.assertIn("report.project.trim().length > 8000", self.js)
        self.assertIn("report.rule_version.trim().length > 8000", self.js)
        self.assertIn("finding[key].trim().length > 8000", self.js)
        self.assertIn('(key !== "evidence" && !finding[key].trim())', self.js)
        self.assertIn('report.commit_sha.trim().toLowerCase()', self.js)
        self.assertIn('finding[key] = finding[key].trim()', self.js)
        self.assertIn("event.target.value = \"\"", self.js)
        self.assertIn("showReport(raw, isSample = false)", self.js)

    def test_report_content_uses_text_nodes_not_html_injection(self):
        self.assertIn("document.createElement", self.js)
        self.assertIn("textContent", self.js)
        self.assertIn("Regel-ID ${finding.rule_id}", self.js)
        self.assertIn("Befund-ID ${finding.id}", self.js)
        self.assertIn('el("span", "status open", "Offen")', self.js)
        self.assertNotRegex(self.js, r"\b(?:innerHTML|outerHTML|insertAdjacentHTML)\b")
        self.assertNotRegex(self.js, r"\beval\s*\(")

    def test_static_page_has_keyboard_focus_and_mobile_layout_rules(self):
        self.assertIn(":focus-visible", self.css)
        self.assertRegex(self.css, r"@media\s*\(max-width\s*:\s*700px\)")
        self.assertIn("prefers-reduced-motion", self.css)

    def test_page_help_is_keyboard_accessible_and_describes_viewer_controls(self):
        self.assertRegex(
            self.html,
            r'<details class="page-help">\s*<summary aria-label="Hilfe zur Seite" aria-controls="page-help-content">\?</summary>',
        )
        self.assertRegex(self.css, r"\.page-help summary\{[^}]*width:44px;height:44px")
        self.assertIn("summary:focus-visible", self.css)
        for phrase in (
            "Bericht öffnen",
            "SARIF-2.1.0",
            "Regelversion",
            "auf die Seite ziehen",
            "Schweregrad und Kategorie",
            "Beleg anzeigen",
            "Rückmeldung als JSON speichern",
            "wird nicht hochgeladen",
        ):
            self.assertIn(phrase, self.html)

    def test_review_page_has_no_remote_asset_dependency(self):
        self.assertNotRegex(self.html + self.css + self.js, r"https?://")
        self.assertNotRegex(self.js, r"\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(")

    def test_agent_review_json_is_unwrapped_before_validation(self):
        self.assertIn('raw.tool === "review"', self.js)
        self.assertIn("validateReport(unwrapAgentResult(raw), isSarif)", self.js)

    def test_sarif_210_converted_and_unwrapped(self):
        self.assertIn('raw.version === "2.1.0"', self.js)
        self.assertIn("convertSarifToReport(raw)", self.js)
        self.assertIn(".sarif", self.html)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for the JavaScript behavior test")
    def test_sarif_does_not_invent_confidence_and_v2_remains_strict(self):
        js = self.js.split('$("report-file").addEventListener', 1)[0]
        checks = """
const sarif = {version: "2.1.0", runs: [{results: [{message: {text: "Example"}}]}]};
const imported = validateReport(unwrapAgentResult(sarif), true);
if (imported.findings[0].confidence !== null) throw new Error("SARIF confidence was invented");
let rejected = false;
try { validateReport(imported); } catch { rejected = true; }
if (!rejected) throw new Error("schema-v2 accepted missing confidence");
imported.findings[0].confidence = 0.6;
validateReport(imported);
"""
        subprocess.run(["node", "-e", js + checks], check=True, capture_output=True, text=True)

    def test_drag_and_drop_and_provenance_badges(self):
        self.assertIn('"dragover"', self.js)
        self.assertIn('"drop"', self.js)
        self.assertIn("provenance", self.js)
        self.assertIn(".provenance", self.css)


if __name__ == "__main__":
    unittest.main()
