from __future__ import annotations

import importlib.resources
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from pruefstand.action_runner import run_action
from pruefstand.brain_review import (
    MAX_DIFF_CHARS,
    BrainReviewConfig,
    BrainReviewError,
    brain_reasons_to_findings,
    build_review_endpoint,
    main,
    review_merge_request,
)
from pruefstand.integrations import run_configured_review
from pruefstand.report import validate_report


class _RecordingServer:
    def __init__(self, handler_fn):
        self.requests: list[dict] = []
        self._handler_fn = handler_fn

        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8") if length else ""
                outer.requests.append(
                    {
                        "path": self.path,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "body": json.loads(raw) if raw else None,
                    }
                )
                status, headers, payload = outer._handler_fn(self.path, self.headers, raw)
                self.send_response(status)
                for key, val in headers.items():
                    self.send_header(key, val)
                self.end_headers()
                if payload is not None:
                    self.wfile.write(payload)

            def log_message(self, format, *args):
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        host, port = self._server.server_address
        return f"http://{host}:{port}", self.requests

    def __exit__(self, exc_type, exc, tb):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)


class BrainReviewUrlAndConfigTests(unittest.TestCase):
    def test_url_guard_allows_https_and_loopback_and_rejects_insecure_remote(self):
        self.assertEqual(
            build_review_endpoint("https://brain.firma.example"),
            "https://brain.firma.example/api/reviews/merge-request",
        )
        self.assertEqual(
            build_review_endpoint("http://localhost:8080/api/reviews/merge-request"),
            "http://localhost:8080/api/reviews/merge-request",
        )
        self.assertEqual(
            build_review_endpoint("http://127.0.0.1:8080"),
            "http://127.0.0.1:8080/api/reviews/merge-request",
        )
        self.assertEqual(
            build_review_endpoint("http://[::1]:8080"),
            "http://[::1]:8080/api/reviews/merge-request",
        )
        with self.assertRaises(BrainReviewError):
            build_review_endpoint("http://brain.firma.example")
        self.assertEqual(
            build_review_endpoint("http://company-brain:8080", allow_insecure_http=True),
            "http://company-brain:8080/api/reviews/merge-request",
        )
        with self.assertRaises(BrainReviewError):
            build_review_endpoint("http://169.254.169.254/latest")
        with self.assertRaises(BrainReviewError):
            build_review_endpoint("https://user:pass@brain.firma.example")

    def test_from_env_opt_in_and_partial_error(self):
        self.assertIsNone(BrainReviewConfig.from_env({}))
        with self.assertRaises(BrainReviewError):
            BrainReviewConfig.from_env({"COMPANY_BRAIN_URL": "https://brain.example"})
        with self.assertRaises(BrainReviewError) as ctx:
            BrainReviewConfig.from_env({"COMPANY_BRAIN_TOKEN": "super-secret-token-xyz"})
        self.assertNotIn("super-secret-token-xyz", str(ctx.exception))


class BrainReviewClientTests(unittest.TestCase):
    def test_local_fail_closed_checks_make_zero_http_calls(self):
        cfg = BrainReviewConfig(base_url="http://127.0.0.1:8080", token="tok-123")
        with (
            patch("urllib.request.build_opener") as opener,
            patch("urllib.request.OpenerDirector") as director,
        ):
            empty_res = review_merge_request(cfg, project="team/app", diff="   \n")
            too_big = review_merge_request(cfg, project="team/app", diff="+" * (MAX_DIFF_CHARS + 1))
            secret_assignment = review_merge_request(
                cfg,
                project="team/app",
                diff="+++ b/a.py\n@@ -0,0 +1 @@\n+api_key = 'synthetic-secret-token-12345'\n",
            )
            gitlab_pat = review_merge_request(
                cfg,
                project="team/app",
                diff="+++ b/a.py\n@@ -0,0 +1 @@\n+glpat-abcdefghij1234567890ab\n",
            )
        opener.assert_not_called()
        director.assert_not_called()
        self.assertFalse(empty_res["ok"])
        self.assertEqual(empty_res["reasons"][0]["code"], "DIFF_REQUIRED")
        self.assertFalse(too_big["ok"])
        self.assertEqual(too_big["reasons"][0]["code"], "DIFF_TOO_LARGE")
        self.assertFalse(secret_assignment["ok"])
        self.assertEqual(secret_assignment["reasons"][0]["code"], "SECRET")
        self.assertFalse(gitlab_pat["ok"])
        self.assertEqual(gitlab_pat["reasons"][0]["code"], "SECRET")

    def test_posts_payload_and_token_to_server_for_ok_and_spec_conflict(self):
        def handle_ok(path, headers, raw):
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps({"ok": True, "reasons": [], "checkedSpecs": ["specs/order.md"]}).encode("utf-8"),
            )

        with _RecordingServer(handle_ok) as (url, requests):
            cfg = BrainReviewConfig(base_url=url, token="brain-svc-token")
            res = review_merge_request(
                cfg,
                project="shop/backend",
                diff="--- a/Order.java\n+++ b/Order.java\n@@ -1 +1 @@\n-old\n+new\n",
                merge_request_iid=17,
                title="Rabattlogik",
                source_branch="feat/rabatt",
                target_branch="main",
                spec_refs=["specs/order.md"],
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["checkedSpecs"], ["specs/order.md"])
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["path"], "/api/reviews/merge-request")
        self.assertEqual(requests[0]["headers"]["x-company-brain-token"], "brain-svc-token")
        self.assertEqual(requests[0]["body"]["mergeRequestIid"], 17)
        self.assertEqual(requests[0]["body"]["specRefs"], ["specs/order.md"])

        def handle_conflict(path, headers, raw):
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "ok": False,
                        "reasons": [
                            {
                                "code": "SPEC_CONFLICT",
                                "summary": "Rabatt widerspricht Spec.",
                                "specPath": "specs/order.md",
                                "quote": "Maximal 10 % Rabatt.",
                            }
                        ],
                        "checkedSpecs": ["specs/order.md"],
                    }
                ).encode("utf-8"),
            )

        with _RecordingServer(handle_conflict) as (url, _):
            cfg = BrainReviewConfig(base_url=url, token="brain-svc-token")
            conflict_res = review_merge_request(
                cfg,
                project="shop/backend",
                diff="+++ b/Order.java\n+discount = 0.5\n",
            )
        self.assertFalse(conflict_res["ok"])
        findings = brain_reasons_to_findings(conflict_res)
        report = validate_report(
            {
                "schema_version": 2,
                "project": "shop/backend",
                "commit_sha": "abcdef012345",
                "rule_version": "company-brain-1",
                "findings": findings,
            }
        )
        schema = json.loads(
            (importlib.resources.files("sdlc_contracts") / "schemas" / "report.schema.json").read_text(encoding="utf-8")
        )
        allowed_fields = set(schema["properties"]["findings"]["items"]["properties"])
        self.assertEqual(set(report["findings"][0]), allowed_fields)
        self.assertEqual(report["findings"][0]["category"], "functional")
        self.assertEqual(report["findings"][0]["severity"], "high")

    def test_redirect_and_401_and_connection_error_fail_closed_without_leaking_token(self):
        secret_tok = "ultra-secret-service-token-999"

        redirected_to: list[str] = []

        def handle_target(path, headers, raw):
            redirected_to.append(headers.get("X-Company-Brain-Token", ""))
            return 200, {"Content-Type": "application/json"}, b'{"ok":true,"reasons":[],"checkedSpecs":[]}'

        with _RecordingServer(handle_target) as (target_url, _):
            def handle_redirect(path, headers, raw):
                return 302, {"Location": f"{target_url}/api/reviews/merge-request"}, b""

            with _RecordingServer(handle_redirect) as (redir_url, _):
                cfg = BrainReviewConfig(base_url=redir_url, token=secret_tok)
                redir_res = review_merge_request(cfg, project="a/b", diff="+x = 1\n")

        self.assertEqual(redirected_to, [])
        self.assertFalse(redir_res["ok"])
        self.assertNotIn(secret_tok, json.dumps(redir_res))

        def handle_401(path, headers, raw):
            return (
                401,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "ok": False,
                        "reasons": [{"code": "UNAUTHENTICATED", "summary": "Bad token", "specPath": "", "quote": ""}],
                        "checkedSpecs": [],
                    }
                ).encode("utf-8"),
            )

        with _RecordingServer(handle_401) as (url, _):
            unauth_res = review_merge_request(
                BrainReviewConfig(base_url=url, token=secret_tok), project="a/b", diff="+x = 1\n"
            )
        self.assertFalse(unauth_res["ok"])
        self.assertEqual(unauth_res["reasons"][0]["code"], "UNAUTHENTICATED")
        self.assertNotIn(secret_tok, json.dumps(unauth_res))

        down_res = review_merge_request(
            BrainReviewConfig(base_url="http://127.0.0.1:1", token=secret_tok, timeout_seconds=0.5),
            project="a/b",
            diff="+x = 1\n",
        )
        self.assertFalse(down_res["ok"])
        self.assertEqual(down_res["reasons"][0]["code"], "BRAIN_UNAVAILABLE")
        self.assertNotIn(secret_tok, json.dumps(down_res))

    def test_cli_exit_codes_and_outputs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            diff_file = tmp / "mr.diff"
            diff_file.write_text("--- a/f.py\n+++ b/f.py\n@@ -0,0 +1 @@\n+x = 1\n", encoding="utf-8")
            out_json = tmp / "decision.json"
            findings_json = tmp / "report.json"

            with _RecordingServer(
                lambda p, h, r: (
                    200,
                    {"Content-Type": "application/json"},
                    b'{"ok": false, "reasons": [{"code": "NO_MATCHING_KNOWLEDGE", "summary": "Keine Doku", "specPath": "", "quote": ""}], "checkedSpecs": []}',
                )
            ) as (url, _):
                with patch.dict(os.environ, {"COMPANY_BRAIN_URL": url, "COMPANY_BRAIN_TOKEN": "tok"}, clear=True):
                    code = main(
                        [
                            "--diff-file",
                            str(diff_file),
                            "--project",
                            "org/app",
                            "--commit-sha",
                            "abcdef0",
                            "--output",
                            str(out_json),
                            "--findings-output",
                            str(findings_json),
                        ]
                    )
            self.assertEqual(code, 2)
            self.assertFalse(json.loads(out_json.read_text(encoding="utf-8"))["ok"])
            parsed_report = json.loads(findings_json.read_text(encoding="utf-8"))
            validate_report(parsed_report)
            self.assertEqual(len(parsed_report["findings"]), 1)

            with _RecordingServer(
                lambda p, h, r: (200, {"Content-Type": "application/json"}, b'{"ok": true, "reasons": [], "checkedSpecs": []}')
            ) as (url, _):
                with patch.dict(os.environ, {"COMPANY_BRAIN_URL": url, "COMPANY_BRAIN_TOKEN": "tok"}, clear=True):
                    ok_code = main(["--diff-file", str(diff_file), "--project", "org/app"])
            self.assertEqual(ok_code, 0)

            with patch.dict(os.environ, {}, clear=True):
                cfg_err = main(["--diff-file", str(diff_file), "--project", "org/app"])
            self.assertEqual(cfg_err, 3)

    def test_opt_in_hooks_in_integrations_and_action_runner(self):
        diff = "--- a/f.py\n+++ b/f.py\n@@ -0,0 +1 @@\n+x = 1\n"
        with patch.dict(os.environ, {}, clear=True):
            plain = run_configured_review(diff, project="org/app", commit_sha="abcdef0")
        self.assertEqual(plain["findings"], [])

        def fail_brain(path, headers, raw):
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "ok": False,
                        "reasons": [{"code": "SPEC_CONFLICT", "summary": "Konflikt", "specPath": "specs/s.md", "quote": "Muss X"}],
                        "checkedSpecs": ["specs/s.md"],
                    }
                ).encode("utf-8"),
            )

        with _RecordingServer(fail_brain) as (url, _):
            with patch.dict(os.environ, {"COMPANY_BRAIN_URL": url, "COMPANY_BRAIN_TOKEN": "tok"}, clear=True):
                merged = run_configured_review(diff, project="org/app", commit_sha="abcdef0")
            self.assertEqual(len(merged["findings"]), 1)
            self.assertEqual(merged["findings"][0]["rule_id"], "COMPANY-BRAIN-SPEC_CONFLICT")

            with tempfile.TemporaryDirectory() as tmpdir:
                tmp = Path(tmpdir)
                diff_file = tmp / "mr.diff"
                diff_file.write_text(diff, encoding="utf-8")
                sarif_file = tmp / "out.sarif"
                report_file = tmp / "report.json"
                change_file = tmp / "change.md"
                gh_out = tmp / "gh_out.txt"
                env = {
                    "INPUT_DIFF_FILE": str(diff_file),
                    "INPUT_SARIF_OUTPUT": str(sarif_file),
                    "INPUT_REPORT_OUTPUT": str(report_file),
                    "INPUT_CHANGE_DOC_OUTPUT": str(change_file),
                    "INPUT_STEP_SUMMARY": "false",
                    "INPUT_FAIL_ON_FINDINGS": "false",
                    "GITHUB_OUTPUT": str(gh_out),
                    "GITHUB_REPOSITORY": "org/app",
                    "GITHUB_SHA": "abcdef0123456789",
                    "COMPANY_BRAIN_URL": url,
                    "COMPANY_BRAIN_TOKEN": "tok",
                }
                exit_code = run_action(env)
                self.assertEqual(exit_code, 1)
                self.assertIn("gate-passed=false", gh_out.read_text(encoding="utf-8"))

    def test_cli_propagates_traceparent_header_to_company_brain(self):
        diff = "--- a/f.py\n+++ b/f.py\n@@ -0,0 +1 @@\n+x = 1\n"

        def ok_brain(path, headers, raw):
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps({"ok": True, "reasons": [], "checkedSpecs": []}).encode("utf-8"),
            )

        with _RecordingServer(ok_brain) as (url, requests_log), tempfile.TemporaryDirectory() as tmpdir:
            diff_file = Path(tmpdir) / "mr.diff"
            diff_file.write_text(diff, encoding="utf-8")
            with patch.dict(
                os.environ,
                {
                    "COMPANY_BRAIN_URL": url,
                    "COMPANY_BRAIN_TOKEN": "tok",
                    "TRACEPARENT": "00-" + "e" * 32 + "-" + "f" * 16 + "-01",
                },
                clear=True,
            ):
                exit_code = main(["--diff-file", str(diff_file), "--project", "org/app"])
            self.assertEqual(exit_code, 0)
            self.assertRegex(
                requests_log[0]["headers"].get("traceparent", ""),
                r"^00-" + "e" * 32 + r"-[0-9a-f]{16}-01$",
            )


if __name__ == "__main__":
    unittest.main()
