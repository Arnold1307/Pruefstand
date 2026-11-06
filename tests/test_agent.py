import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pruefstand.agent import resolve_command, run_command
from pruefstand.agent_cli import main as agent_main
from pruefstand.ai_handler import handler_from_env
from pruefstand.config import ConfigError, load_settings, parse_overrides
from pruefstand.git_providers import MergeRequest, parse_gitlab_mr_url
from pruefstand.integrations import IntegrationError
from pruefstand.pr_processing import (
    added_locations, compress_diff, estimate_effort, format_patch_with_line_numbers, parse_unified_diff)

DIFF = """diff --git a/src/pay.py b/src/pay.py
--- a/src/pay.py
+++ b/src/pay.py
@@ -10,3 +10,4 @@ def pay(amount):
     total = amount
-    log(total)
+    if amount < 0:
+        raise ValueError("negative")
     return total
diff --git a/tests/test_pay.py b/tests/test_pay.py
new file mode 100644
--- /dev/null
+++ b/tests/test_pay.py
@@ -0,0 +1,2 @@
+def test_negative():
+    pass
diff --git a/old.txt b/old.txt
deleted file mode 100644
--- a/old.txt
+++ /dev/null
@@ -1 +0,0 @@
-gone
"""
SECRET_DIFF = """diff --git a/app.env b/app.env
--- a/app.env
+++ b/app.env
@@ -0,0 +1 @@
+API_TOKEN="synthetic-value-1234567890"
"""
MR = MergeRequest(project="team/repo", commit_sha="abcdef012345", diff=DIFF, title="Negative Beträge")


class FakeHandler:
    model = "fake"

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def chat(self, system, user):
        self.calls.append((system, user))
        return self.answer


def no_context(query):
    return []


class ConfigTests(unittest.TestCase):
    def test_defaults_and_overrides(self):
        settings = load_settings(overrides=parse_overrides(
            ["--pr_reviewer.num_max_findings=3", "--pr_compression.ignore_globs=*.lock,*.svg"]))
        self.assertEqual(settings.get("pr_reviewer", "num_max_findings"), 3)
        self.assertEqual(settings.get("pr_compression", "ignore_globs"), ["*.lock", "*.svg"])
        self.assertFalse(settings.get("config", "publish_output"))

    def test_rejects_unknown_keys_bad_types_and_publishing(self):
        for override in (["--pr_reviewer.unknown=1"], ["--nope.key=1"], ["--pr_reviewer.num_max_findings=abc"],
                         ["--config.publish_output=true"], ["--config.max_model_chars=10"]):
            with self.subTest(override=override), self.assertRaises(ConfigError):
                load_settings(overrides=parse_overrides(override))
        with self.assertRaises(ConfigError):
            parse_overrides(["--verbose"])

    def test_shipped_example_config_and_prompts_load(self):
        example = Path(__file__).resolve().parents[1] / "examples" / "pruefstand.toml"
        settings = load_settings(example)
        self.assertEqual(settings.get("pr_reviewer", "num_max_findings"), 3)
        for section in ("pr_reviewer", "pr_description", "pr_code_suggestions", "pr_questions"):
            self.assertIn("JSON-Format", settings.prompts[section]["instructions"])

    def test_repository_config_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".pruefstand.toml"
            path.write_text('[pr_reviewer]\nextra_instructions = "Zahlungsdaten nie loggen"\n', encoding="utf-8")
            settings = load_settings(path)
            self.assertEqual(settings.get("pr_reviewer", "extra_instructions"), "Zahlungsdaten nie loggen")
            path.write_text('[config]\npublish_output = true\n', encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_settings(path)


class PrProcessingTests(unittest.TestCase):
    def test_parses_files_and_line_numbers(self):
        patches = parse_unified_diff(DIFF)
        self.assertEqual([p.path for p in patches], ["src/pay.py", "tests/test_pay.py", "old.txt"])
        self.assertEqual(patches[0].added_lines(), {11, 12})
        self.assertTrue(patches[1].is_new)
        self.assertTrue(patches[2].is_deleted)
        self.assertIn(("tests/test_pay.py", 1), added_locations(DIFF))

    def test_formats_new_and_old_hunks(self):
        text = format_patch_with_line_numbers(parse_unified_diff(DIFF)[0])
        self.assertIn("## Datei: 'src/pay.py'", text)
        self.assertIn("__new hunk__\n10      total = amount\n11 +    if amount < 0:", text)
        self.assertIn("__old hunk__\n     total = amount\n-    log(total)", text)

    def test_compression_respects_budget_and_skips(self):
        patches = parse_unified_diff(DIFF)
        full = compress_diff(patches, max_chars=10_000)
        self.assertEqual(full.included, ["src/pay.py", "tests/test_pay.py"])
        self.assertEqual(full.skipped, ["old.txt"])
        tight = compress_diff(patches, max_chars=120)
        self.assertEqual(tight.included, ["tests/test_pay.py"])
        self.assertEqual(tight.omitted, ["src/pay.py"])
        ignored = compress_diff(patches, max_chars=10_000, ignore_globs=["test_*.py"])
        self.assertIn("tests/test_pay.py", ignored.skipped)
        self.assertEqual(estimate_effort(patches), 1)


class ProviderTests(unittest.TestCase):
    def test_mr_url_must_match_configured_instance(self):
        with patch.dict(os.environ, {"PRUEFSTAND_GITLAB_URL": "https://gitlab.example/gl"}, clear=True):
            self.assertEqual(parse_gitlab_mr_url("https://gitlab.example/gl/group/sub/repo/-/merge_requests/12"),
                             ("https://gitlab.example/gl", "group/sub/repo", "12"))
            with self.assertRaisesRegex(IntegrationError, "configured GitLab"):
                parse_gitlab_mr_url("https://evil.example/group/repo/-/merge_requests/1")
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(IntegrationError):
            parse_gitlab_mr_url("https://gitlab.example/group/repo/-/merge_requests/1")

    def test_handler_requires_both_opt_ins(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(handler_from_env())
        with patch.dict(os.environ, {"PRUEFSTAND_LLM_ENABLED": "true"}, clear=True), \
                self.assertRaisesRegex(IntegrationError, "authorization"):
            handler_from_env()


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings()

    def test_commands_and_aliases(self):
        self.assertEqual(resolve_command("/review"), "review")
        self.assertEqual(resolve_command("improve_code"), "improve")
        with self.assertRaises(ValueError):
            resolve_command("merge")

    def test_review_without_model_is_deterministic(self):
        result = run_command("review", MR, self.settings, None, context_loader=no_context)
        self.assertFalse(result.model_used)
        self.assertEqual(result.data["report"]["findings"], [])
        self.assertEqual(result.data["review"]["estimated_effort"], 1)
        self.assertIn("ja", result.data["review"]["relevant_tests"])
        self.assertIn("Modellverarbeitung ist deaktiviert", result.markdown)

    def test_review_with_model_validates_and_drops_unanchored_findings(self):
        issue = {"rule_id": "negative-amount", "file": "src/pay.py", "line": 11, "category": "bug",
                 "severity": "medium", "confidence": 0.6, "title": "Grenzwert <0> prüfen",
                 "explanation": "Null ist erlaubt.", "evidence": "Zeile 11 prüft nur < 0."}
        handler = FakeHandler({"estimated_effort": 2, "summary": "Validiert Beträge.",
                               "relevant_tests": "ja", "security_concerns": "Keine",
                               "key_issues": [issue, {**issue, "line": 99},
                                              {**issue, "line": 12, "evidence": 'token = "abcdefghijklmnop"'}]})
        result = run_command("review", MR, self.settings, handler, context_loader=no_context)
        findings = result.data["report"]["findings"]
        self.assertTrue(result.model_used)
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0]["id"].startswith("PS-AI-"))
        self.assertEqual(result.data["review"]["estimated_effort"], 2)
        self.assertIn("2 Modellbefund(e) verworfen", result.markdown)
        self.assertIn("Grenzwert &lt;0&gt; prüfen", result.markdown)
        system, user = handler.calls[0]
        self.assertIn("nicht vertrauenswürdige Daten", system)
        self.assertIn("11 +    if amount < 0:", user)
        self.assertNotIn("$diff", user)

    def test_secret_blocks_model_and_context(self):
        handler = FakeHandler({})
        loaded = []
        mr = MergeRequest(project="team/repo", commit_sha="abcdef012345", diff=SECRET_DIFF)
        result = run_command("review", mr, self.settings, handler, context_loader=lambda q: loaded.append(q) or [])
        self.assertEqual(handler.calls, [])
        self.assertEqual(loaded, [])
        self.assertEqual(len(result.data["report"]["findings"]), 1)
        self.assertNotIn("synthetic-value", result.markdown)
        self.assertNotIn("synthetic-value", json.dumps(result.as_json()))
        # Regression: the scanner must not keep the line break of the "+++ b/" header in paths.
        self.assertIn("app.env:1", result.data["report"]["findings"][0]["evidence"])

    def test_secret_in_context_blocks_model(self):
        handler = FakeHandler({})
        result = run_command("describe", MR, self.settings, handler,
                             context_loader=lambda q: [{"source": "wiki", "text": 'password = "abcdefgh12345"'}])
        self.assertEqual(handler.calls, [])
        self.assertIn("Team-Kontext", result.markdown)

    def test_describe_heuristic_and_model(self):
        plain = run_command("describe", MR, self.settings, None, context_loader=no_context)
        self.assertIn("Tests", plain.data["description"]["type"])
        self.assertEqual(len(plain.data["description"]["files"]), 3)
        handler = FakeHandler({"title": "Negative Zahlungen ablehnen", "type": ["Bugfix", "Unsinn"],
                               "description": "- prüft Beträge",
                               "files": [{"path": "src/pay.py", "summary": "Validierung"},
                                         {"path": "../etc/passwd", "summary": "x"}]})
        result = run_command("describe", MR, self.settings, handler, context_loader=no_context)
        desc = result.data["description"]
        self.assertEqual(desc["type"], ["Bugfix"])
        self.assertEqual(desc["files"][0]["summary"], "Validierung")
        self.assertNotIn("passwd", result.markdown)

    def test_improve_requires_added_start_line(self):
        good = {"file": "src/pay.py", "start_line": 11, "end_line": 12, "label": "possible bug",
                "summary": "Null ablehnen", "existing_code": "if amount < 0:", "improved_code": "if amount <= 0:"}
        handler = FakeHandler({"suggestions": [good, {**good, "start_line": 10}, {**good, "file": "x.py"}]})
        result = run_command("improve", MR, self.settings, handler, context_loader=no_context)
        self.assertEqual(len(result.data["suggestions"]), 1)
        self.assertIn("if amount <= 0:", result.markdown)
        offline = run_command("improve", MR, self.settings, None, context_loader=no_context)
        self.assertEqual(offline.data["suggestions"], [])

    def test_improve_self_reflection_scores_filters_and_sorts(self):
        base = {"file": "src/pay.py", "start_line": 11, "end_line": 11, "label": "possible bug",
                "existing_code": "if amount < 0:", "improved_code": "if amount <= 0:"}
        suggestions = {"suggestions": [{**base, "summary": "A"}, {**base, "summary": "B"}, {**base, "summary": "C"}]}
        scores = {"scores": [{"index": 0, "score": 3, "why": "ok"}, {"index": 1, "score": 0, "why": "falsch"},
                             {"index": 2, "score": 9, "why": "wichtig"}, {"index": 7, "score": 10}]}

        class TwoStep(FakeHandler):
            def chat(self, system, user):
                self.calls.append((system, user))
                return suggestions if len(self.calls) == 1 else scores

        handler = TwoStep(None)
        result = run_command("improve", MR, self.settings, handler, context_loader=no_context)
        self.assertEqual(len(handler.calls), 2)
        self.assertIn('"summary": "A"', handler.calls[1][1])
        self.assertEqual([(s["summary"], s["score"]) for s in result.data["suggestions"]], [("C", 9), ("A", 3)])
        self.assertIn("9/10", result.markdown)
        no_reflect = load_settings(overrides=parse_overrides(["--pr_code_suggestions.self_reflection=false"]))
        handler = TwoStep(None)
        run_command("improve", MR, no_reflect, handler, context_loader=no_context)
        self.assertEqual(len(handler.calls), 1)

    def test_describe_uses_configured_labels(self):
        settings = load_settings(overrides=parse_overrides(["--pr_description.custom_labels=Bugfix,Payments"]))
        handler = FakeHandler({"title": "T", "type": ["Payments", "Feature"], "description": "D", "files": []})
        result = run_command("describe", MR, settings, handler, context_loader=no_context)
        self.assertEqual(result.data["description"]["type"], ["Payments"])
        self.assertIn("Bugfix, Payments", handler.calls[0][1])
        with self.assertRaises(ConfigError):
            load_settings(overrides=parse_overrides(["--pr_description.custom_labels="]))

    def test_update_changelog_draft(self):
        offline = run_command("changelog", MR, self.settings, None, context_loader=no_context)
        self.assertEqual(offline.data["changelog"]["entries"], ["Negative Beträge"])
        handler = FakeHandler({"section": "Fixed", "entries": ["- Negative Beträge werden abgelehnt",
                                                               'api_key = "abcdefghijklmnop"']})
        result = run_command("update_changelog", MR, self.settings, handler, context_loader=no_context)
        self.assertEqual(result.data["changelog"], {"section": "Fixed",
                                                    "entries": ["Negative Beträge werden abgelehnt"]})
        self.assertIn("### Fixed", result.markdown)
        self.assertIn("1 Changelog-Eintrag", result.markdown)

    def test_help_lists_all_commands(self):
        result = run_command("help", MR, self.settings, None)
        for name in ("review", "describe", "improve", "ask", "update_changelog"):
            self.assertIn(f"`{name}`", result.markdown)

    def test_ask(self):
        handler = FakeHandler({"answer": "Es fehlt ein Test für 0."})
        result = run_command("ask", MR, self.settings, handler, args=["Was", "fehlt?"], context_loader=no_context)
        self.assertEqual(result.data["answer"], "Es fehlt ein Test für 0.")
        self.assertIn("Was fehlt?", handler.calls[0][1])
        with self.assertRaises(ValueError):
            run_command("ask", MR, self.settings, handler, args=[], context_loader=no_context)


class AgentCliTests(unittest.TestCase):
    def run_cli(self, argv, env=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, env or {}, clear=True), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = agent_main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_local_diff_review_markdown_and_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mr.diff"
            path.write_text(SECRET_DIFF, encoding="utf-8")
            base = ["--diff", str(path), "--project", "team/repo", "--commit", "abcdef0"]
            code, out, _ = self.run_cli(base + ["review"])
            self.assertEqual(code, 0)
            self.assertIn("## Prüfstand-Review", out)
            code, out, _ = self.run_cli(base + ["--format", "json", "--fail-on-findings", "review"])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["report"]["schema_version"], 2)
            code, _, err = self.run_cli(base + ["--config.publish_output=true", "review"])
            self.assertEqual(code, 2)
            self.assertIn("never writes", err)

    def test_help_needs_no_merge_request_source(self):
        code, out, _ = self.run_cli(["help"])
        self.assertEqual(code, 0)
        self.assertIn("update_changelog", out)

    def test_missing_source_configuration_fails_cleanly(self):
        code, _, err = self.run_cli(["review"])
        self.assertEqual(code, 2)
        self.assertIn("must be configured", err)

    def test_github_source_cli(self):
        from pruefstand.integrations import fetch_github_pr

        # Missing GITHUB_TOKEN aborts with clear error (exit code 2)
        code, _, err = self.run_cli(["--source", "github", "--github-repo", "owner/repo", "--github-pr", "12", "review"])
        self.assertEqual(code, 2)
        self.assertIn("GITHUB_TOKEN", err)

        # Stub transport returns valid PR data and diff
        def stub_transport(url, headers=None):
            if "/files" in url:
                return [{"filename": "src/pay.py", "status": "modified", "patch": "@@ -1,1 +1,2 @@\n+print(1)\n"}], {}
            return {
                "head": {"sha": "abcdef0123456789abcdef0123456789abcdef01", "ref": "feature"},
                "base": {"ref": "main"},
                "title": "Fix pay",
                "body": "PR description",
            }, {}

        with patch("pruefstand.git_providers.fetch_github_pr", side_effect=lambda *a, **kw: fetch_github_pr(*a, transport=stub_transport)):
            code, out, err = self.run_cli(
                ["--source", "github", "--github-repo", "owner/repo", "--github-pr", "12", "review"],
                env={"GITHUB_TOKEN": "ghp_mock_token"},
            )
            self.assertEqual(code, 0)
            self.assertIn("## Prüfstand-Review", out)


if __name__ == "__main__":
    unittest.main()


LOG_DIFF = """diff --git a/src/pay.py b/src/pay.py
--- a/src/pay.py
+++ b/src/pay.py
@@ -1,1 +1,3 @@
 def pay(card_number):
+    logger.info("card", card_number)
+    return True
"""
CHECKLIST = Path(__file__).resolve().parents[1] / "examples" / "compliance-checklist.toml"


class ComplianceTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings()
        self.mr = MergeRequest(project="team/repo", commit_sha="abcdef012345", diff=LOG_DIFF)

    def test_pattern_rules_work_without_model_and_hide_line_content(self):
        result = run_command("compliance", self.mr, self.settings, None,
                             options={"checklist": str(CHECKLIST)}, context_loader=no_context)
        status = {item["id"]: item["status"] for item in result.data["compliance"]}
        self.assertEqual(status["no-payment-logging"], "verletzt")
        self.assertEqual(status["endpoint-authorization"], "nicht prüfbar")
        finding = result.data["report"]["findings"][0]
        self.assertEqual((finding["file"], finding["line"], finding["rule_id"]), ("src/pay.py", 2, "no-payment-logging"))
        self.assertNotIn("logger.info", json.dumps(result.as_json()))
        self.assertIn("❌ verletzt", result.markdown)

    def test_model_statuses_need_anchors_and_cannot_override_pattern_hits(self):
        handler = FakeHandler({"rules": [
            {"id": "no-payment-logging", "status": "erfüllt"},
            {"id": "endpoint-authorization", "status": "verletzt", "file": "src/pay.py", "line": 1,
             "explanation": "x", "evidence": "y"},
            {"id": "tests-for-changes", "status": "verletzt", "file": "src/pay.py", "line": 3,
             "explanation": "Kein Test.", "evidence": "Nur src/pay.py geändert."},
            {"id": "unknown", "status": "erfüllt"}]})
        result = run_command("compliance", self.mr, self.settings, handler,
                             options={"checklist": str(CHECKLIST)}, context_loader=no_context)
        status = {item["id"]: (item["status"], item["source"]) for item in result.data["compliance"]}
        self.assertEqual(status["no-payment-logging"][0], "verletzt")
        self.assertEqual(status["endpoint-authorization"], ("nicht prüfbar", "Modell ohne gültigen Beleg"))
        self.assertEqual(status["tests-for-changes"], ("verletzt", "Modell"))
        self.assertIn("Zahlungsdaten nie loggen", handler.calls[0][1])

    def test_checklist_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "c.toml"
            for body in ('[[rules]]\nid = "Bad ID"\ntitle = "t"\n',
                         '[[rules]]\nid = "a"\ntitle = "t"\npattern = "("\n',
                         '[[rules]]\nid = "a"\ntitle = "t"\nshell = "rm"\n',
                         'other = 1\n'):
                path.write_text(body, encoding="utf-8")
                with self.subTest(body=body), self.assertRaises(ConfigError):
                    run_command("compliance", self.mr, self.settings, None,
                                options={"checklist": str(path)}, context_loader=no_context)
        with self.assertRaisesRegex(ValueError, "checklist"):
            run_command("compliance", self.mr, self.settings, None, context_loader=no_context)


class LocalGitProviderTests(unittest.TestCase):
    def test_rejects_option_like_or_range_base(self):
        from pruefstand.git_providers import LocalGitProvider
        for base in ("--output=x", "main..evil", "a b"):
            with self.subTest(base=base), self.assertRaises(ValueError):
                LocalGitProvider(Path("."), base=base)

    def test_runs_only_hardened_read_only_git_commands(self):
        from pruefstand.git_providers import LocalGitProvider
        outputs = {"rev-parse": b"abcdef0123456789abcdef0123456789abcdef01\n", "diff": LOG_DIFF.encode(),
                   "log": b"Titel\n"}
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            sub = next(part for part in cmd[1:] if not part.startswith("-") and "=" not in part)
            out = outputs[sub] if sub != "rev-parse" or "--verify" in cmd else b"feature/x\n"
            return type("Done", (), {"returncode": 0, "stdout": out})()

        with patch("subprocess.run", side_effect=fake_run):
            mr = LocalGitProvider(Path("."), base="origin/main", project="team/repo").get_merge_request()
        self.assertEqual(mr.commit_sha, "abcdef0123456789abcdef0123456789abcdef01")
        self.assertEqual((mr.title, mr.source_branch, mr.target_branch), ("Titel", "feature/x", "origin/main"))
        for cmd in calls:
            self.assertIn("diff.external=", cmd)
            self.assertIn("core.fsmonitor=false", cmd)
        diff_cmd = next(c for c in calls if "diff" in c)
        self.assertIn("--no-textconv", diff_cmd)
        self.assertIn("--no-ext-diff", diff_cmd)
        self.assertIn("origin/main...abcdef0123456789abcdef0123456789abcdef01", diff_cmd)


class RecordReplayTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings()
        self.issue = {"rule_id": "negative-amount", "file": "src/pay.py", "line": 11, "category": "bug",
                      "severity": "medium", "confidence": 0.6, "title": "Null prüfen",
                      "explanation": "Null ist erlaubt.", "evidence": "Zeile 11 prüft nur < 0."}

    def test_record_then_replay_offline_and_detect_prompt_changes(self):
        from pruefstand.ai_handler import RecordingHandler, ReplayHandler
        live = FakeHandler({"estimated_effort": 2, "summary": "S", "relevant_tests": "ja",
                            "security_concerns": "Keine", "key_issues": [self.issue]})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rec.jsonl"
            recorded = run_command("review", MR, self.settings, RecordingHandler(live, path),
                                   context_loader=no_context)
            content = path.read_text(encoding="utf-8")
            self.assertNotIn("amount < 0", content)  # prompts and diff are not stored
            replayed = run_command("review", MR, self.settings, ReplayHandler(path), context_loader=no_context)
            self.assertEqual(replayed.data["report"], recorded.data["report"])
            changed = load_settings(overrides=parse_overrides(["--pr_reviewer.extra_instructions=Neu"]))
            with self.assertRaisesRegex(IntegrationError, "no recorded model response"):
                run_command("review", MR, changed, ReplayHandler(path), context_loader=no_context)
            path.write_text('{"key": 1}\n', encoding="utf-8")
            with self.assertRaisesRegex(IntegrationError, "invalid shape"):
                ReplayHandler(path)

    def test_build_handler_rules(self):
        from pruefstand.ai_handler import build_handler
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(build_handler())
            with self.assertRaisesRegex(IntegrationError, "recording requires"):
                build_handler(record="x.jsonl")
            with self.assertRaises(ValueError):
                build_handler(record="a", replay="b")

    def test_regression_runner_with_agent_engine_and_replay(self):
        from pruefstand.ai_handler import RecordingHandler
        from pruefstand.regression_run_cli import run
        template = json.loads((Path(__file__).resolve().parents[1] / "eval" / "regression" /
                               "manifest.template.json").read_text(encoding="utf-8"))
        case = json.loads((Path(__file__).resolve().parents[1] / "eval" / "regression" /
                           "case.template.json").read_text(encoding="utf-8"))
        case.update(split="holdout", adjudication="accepted")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cases").mkdir()
            (root / "cases" / "CASE-0001.diff").write_text(DIFF, encoding="utf-8")
            (root / "manifest.json").write_text(json.dumps(dict(template, cases=[case])), encoding="utf-8")
            recording = root / "rec.jsonl"
            live = FakeHandler({"estimated_effort": 1, "summary": "S", "relevant_tests": "ja",
                                "security_concerns": "Keine", "key_issues": [self.issue]})
            # Empty environment: no team context is configured, so context loading returns [].
            with patch.dict(os.environ, {}, clear=True), \
                    patch("pruefstand.ai_handler.handler_from_env", return_value=live):
                run(root / "manifest.json", root / "out-live", "holdout", engine="agent", record=recording)
                run(root / "manifest.json", root / "out-replay", "holdout", engine="agent", replay=recording)
            live_report = json.loads((root / "out-live" / "CASE-0001.json").read_text(encoding="utf-8"))
            replay_report = json.loads((root / "out-replay" / "CASE-0001.json").read_text(encoding="utf-8"))
            self.assertEqual(live_report, replay_report)
            self.assertEqual(live_report["findings"][0]["rule_id"], "negative-amount")
            with self.assertRaisesRegex(ValueError, "require --engine agent"):
                run(root / "manifest.json", root / "x", "holdout", replay=recording)


class OpenRouterHandlerTests(unittest.TestCase):
    def call(self, base, response, **kwargs):
        from pruefstand.ai_handler import OpenAICompatibleHandler
        handler = OpenAICompatibleHandler(base, "test-key", "vendor/model", **kwargs)
        with patch("pruefstand.ai_handler._json_request", return_value=(response, {})) as request:
            result = handler.chat("sys", "user")
        return result, request.call_args

    def test_openrouter_routes_privately_and_requires_json_mode(self):
        ok = {"choices": [{"message": {"content": '{"answer": "x"}'}, "finish_reason": "stop"}]}
        result, call = self.call("https://openrouter.ai/api/v1", ok, zdr=True)
        body, headers = call.kwargs["body"], call.kwargs["headers"]
        self.assertEqual(result, {"answer": "x"})
        self.assertEqual(call.args[0], "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(body["provider"], {"require_parameters": True, "data_collection": "deny", "zdr": True})
        self.assertNotIn("temperature", body)
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual(headers["X-Title"], "Pruefstand")
        _, call = self.call("https://api.openai.com/v1", ok)
        self.assertNotIn("provider", call.kwargs["body"])
        self.assertEqual(call.kwargs["body"]["temperature"], 0)

    def test_fenced_json_errors_in_200_and_truncation(self):
        fenced = {"choices": [{"message": {"content": '```json\n{"answer": "x"}\n```'}}]}
        self.assertEqual(self.call("https://openrouter.ai/api/v1", fenced)[0], {"answer": "x"})
        for response, message in (
                ({"error": {"message": "secret-ish detail", "code": 402}}, "reported an error"),
                ({"choices": [{"error": {"code": 502}, "message": {"content": "{}"}}]}, "reported an error"),
                ({"choices": [{"message": {"content": '{"a": 1'}, "finish_reason": "length"}]}, "truncated"),
                ({"choices": [{"message": {"content": "kein json"}}]}, "invalid structured")):
            with self.subTest(response=response), self.assertRaisesRegex(IntegrationError, message) as ctx:
                self.call("https://openrouter.ai/api/v1", response)
            self.assertNotIn("secret-ish", str(ctx.exception))

    def test_zdr_flag_from_environment(self):
        env = {"PRUEFSTAND_LLM_ENABLED": "true", "PRUEFSTAND_LLM_ALLOW_SOURCE": "true",
               "PRUEFSTAND_LLM_BASE_URL": "https://openrouter.ai/api/v1", "PRUEFSTAND_LLM_API_KEY": "k",
               "PRUEFSTAND_LLM_MODEL": "vendor/model", "PRUEFSTAND_LLM_OPENROUTER_ZDR": "true"}
        with patch.dict(os.environ, env, clear=True):
            handler = handler_from_env()
        self.assertTrue(handler.openrouter and handler.zdr)


class ReviewerRegressionTests(unittest.TestCase):
    def test_repeated_model_issue_does_not_break_report_validation(self):
        issue = {"rule_id": "negative-amount", "file": "src/pay.py", "line": 11, "category": "bug",
                 "severity": "medium", "confidence": 0.6, "title": "Null prüfen",
                 "explanation": "Null ist erlaubt.", "evidence": "Zeile 11 prüft nur < 0."}
        handler = FakeHandler({"estimated_effort": True, "key_issues": [issue, dict(issue)]})
        result = run_command("review", MR, load_settings(), handler, context_loader=no_context)
        self.assertEqual(len(result.data["report"]["findings"]), 1)
        # JSON true is not a valid effort score; the heuristic estimate stays.
        self.assertEqual(result.data["review"]["effort_source"], "Heuristik nach Diffgröße")

    def test_total_team_context_is_bounded(self):
        from pruefstand.integrations import MAX_CONTEXT_CHARS
        big = [{"source": f"s{i}", "text": "x" * (MAX_CONTEXT_CHARS // 2 + 1)} for i in range(2)]
        with self.assertRaisesRegex(IntegrationError, "context exceeds"):
            run_command("review", MR, load_settings(), FakeHandler({}), context_loader=lambda q: big)
