import json
import os
import unittest
import urllib.error
from unittest.mock import patch, MagicMock

from pruefstand.integrations import (
    CompanyMcpClient,
    IntegrationError,
    SkillPlatformClient,
    _NoRedirect,
    _json_request,
    fetch_gitlab_mr_diff,
    review_with_openai_compatible_model,
    run_configured_review,
    MAX_HTTP_BYTES,
)
from pruefstand.diff_scan import contains_secret_indicators


class GitLabReadAdapterTests(unittest.TestCase):
    def test_reads_pages_and_rechecks_the_commit_snapshot(self):
        calls = []

        def response(url, **kwargs):
            calls.append((url, kwargs))
            if url.endswith("/diffs?per_page=100&page=1&unidiff=true"):
                return ([{"old_path": "src/a.py", "new_path": "src/a.py",
                          "diff": "@@ -0,0 +1 @@\n+pass\n"}], {"x-next-page": "2"})
            if url.endswith("/diffs?per_page=100&page=2&unidiff=true"):
                return ([], {"x-next-page": ""})
            return ({"diff_refs": {"head_sha": "ABCDEF012345"}}, {})

        with patch("pruefstand.integrations._json_request", side_effect=response):
            diff, sha = fetch_gitlab_mr_diff("https://gitlab.example", "team/repo", "7", "job-token", job_token=True)

        self.assertEqual(sha, "abcdef012345")
        self.assertIn("+++ b/src/a.py", diff)
        self.assertEqual(len(calls), 4)
        self.assertTrue(all(call[1]["headers"]["JOB-TOKEN"] == "job-token" for call in calls))

    def test_handles_complex_diff_rows_rename_delete_and_binary(self):
        replies = [
            ({"diff_refs": {"head_sha": "abcdef012345"}}, {}),
            ([
                {"old_path": "old_name.py", "new_path": "new_name.py",
                 "diff": "@@ -1 +1 @@\n-old\n+new\n"},
                {"old_path": "deleted.py", "new_path": "deleted.py",
                 "diff": "@@ -1 +0,0 @@\n-dead\n"},
                {"old_path": "binary.png", "new_path": "binary.png", "diff": None},
                "not-a-dict",
            ], {"x-next-page": ""}),
            ({"diff_refs": {"head_sha": "abcdef012345"}}, {}),
        ]
        with patch("pruefstand.integrations._json_request", side_effect=replies):
            diff, sha = fetch_gitlab_mr_diff("https://gitlab.example", "team/repo", "12", "token")

        self.assertEqual(sha, "abcdef012345")
        self.assertIn("diff --git a/old_name.py b/new_name.py", diff)
        self.assertIn("diff --git a/deleted.py b/deleted.py", diff)
        self.assertNotIn("binary.png", diff)

    def test_rejects_head_change_during_pagination(self):
        replies = [
            ({"diff_refs": {"head_sha": "abcdef012345"}}, {}),
            ([], {"x-next-page": ""}),
            ({"diff_refs": {"head_sha": "fedcba987654"}}, {}),
        ]
        with patch("pruefstand.integrations._json_request", side_effect=replies):
            with self.assertRaisesRegex(IntegrationError, "head changed"):
                fetch_gitlab_mr_diff("https://gitlab.example", "team/repo", "7", "token")

    def test_rejects_non_https_remote_url(self):
        with self.assertRaisesRegex(IntegrationError, "HTTPS"):
            fetch_gitlab_mr_diff("http://gitlab.example", "team/repo", "7", "token")

    def test_rejects_invalid_iid_format(self):
        for bad_iid in ("0", "-1", "abc", "1.5", ""):
            with self.subTest(bad_iid=bad_iid):
                with self.assertRaisesRegex(IntegrationError, "positive integer"):
                    fetch_gitlab_mr_diff("https://gitlab.example", "team/repo", bad_iid, "token")

    def test_rejects_invalid_head_sha(self):
        with patch("pruefstand.integrations._json_request", return_value=({"diff_refs": {"head_sha": "invalid!"}}, {})):
            with self.assertRaisesRegex(IntegrationError, "valid MR head SHA"):
                fetch_gitlab_mr_diff("https://gitlab.example", "team/repo", "1", "token")

    def test_rejects_exceeded_pagination_limit(self):
        replies = [({"diff_refs": {"head_sha": "abcdef012345"}}, {})]
        for page in range(1, 22):
            replies.append(([{"old_path": f"src/{page}.py", "new_path": f"src/{page}.py", "diff": "@@ -0,0 +1 @@\n+x\n"}],
                            {"x-next-page": str(page + 1)}))

        with patch("pruefstand.integrations._json_request", side_effect=replies):
            with self.assertRaisesRegex(IntegrationError, "pagination exceeded 20 pages"):
                fetch_gitlab_mr_diff("https://gitlab.example", "team/repo", "1", "token")

    def test_rejects_exceeded_diff_size_limit(self):
        huge_chunk = "+" + ("x" * 1_000_000) + "\n"
        replies = [
            ({"diff_refs": {"head_sha": "abcdef012345"}}, {}),
            ([
                {"old_path": f"file{i}.txt", "new_path": f"file{i}.txt", "diff": huge_chunk}
                for i in range(6)
            ], {"x-next-page": ""}),
        ]
        with patch("pruefstand.integrations._json_request", side_effect=replies):
            with self.assertRaisesRegex(IntegrationError, "exceeds the configured size limit"):
                fetch_gitlab_mr_diff("https://gitlab.example", "team/repo", "1", "token")


class ContextAdapterTests(unittest.TestCase):
    def test_context_endpoint_requires_exact_host_allowlist(self):
        with patch.dict(os.environ, {"PRUEFSTAND_CONTEXT_ALLOWED_HOSTS": "skills.example,mcp.example"}, clear=True):
            SkillPlatformClient("https://skills.example", "reader-token")
            CompanyMcpClient("https://mcp.example/mcp", "reader-token")
            with self.assertRaisesRegex(IntegrationError, "allowlist"):
                CompanyMcpClient("https://other.example/mcp", "reader-token")

    def test_context_endpoint_rejects_private_ip_even_if_allowlisted(self):
        with patch.dict(os.environ, {"PRUEFSTAND_CONTEXT_ALLOWED_HOSTS": "127.0.0.1,10.0.0.2"}, clear=True):
            with self.assertRaisesRegex(IntegrationError, "public host"):
                SkillPlatformClient("https://10.0.0.2", "reader-token")

    def test_skill_platform_search_is_read_only_and_deduplicates_results(self):
        calls = []

        def response(url, **kwargs):
            calls.append(url)
            return ([{"skill": {"slug": "payment-logging", "contentMarkdown": "Never log payment data."}}], {})

        with patch.dict(os.environ, {"PRUEFSTAND_CONTEXT_ALLOWED_HOSTS": "skills.example"}, clear=True), \
             patch("pruefstand.integrations._json_request", side_effect=response):
            items = SkillPlatformClient("https://skills.example", "reader-token").team_rules("billing")

        self.assertEqual(len(items), 1)
        self.assertIn("Never log", items[0]["text"])
        self.assertEqual(len(calls), 4)
        self.assertTrue(all("/api/skills/search?q=" in url for url in calls))

    def test_skill_platform_rejects_non_https(self):
        with self.assertRaisesRegex(IntegrationError, "HTTPS"):
            SkillPlatformClient("http://skills.example", "reader-token")

    def test_company_mcp_rejects_non_https(self):
        with patch.dict(os.environ, {"PRUEFSTAND_CONTEXT_ALLOWED_HOSTS": "mcp.example"}, clear=True):
            with self.assertRaisesRegex(IntegrationError, "HTTPS"):
                CompanyMcpClient("http://mcp.example/mcp", "reader-token")

    def test_mcp_tool_calls_are_initialized_and_read_only(self):
        replies = [
            ({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-03-26"}},
             {"mcp-session-id": "session-1"}),
            (None, {"mcp-session-id": "session-1"}),
            ({"jsonrpc": "2.0", "id": 3,
              "result": {"structuredContent": [{"name": "security", "type": "PROMPT"}]}},
             {"mcp-session-id": "session-1"}),
        ]
        with patch("pruefstand.integrations._json_request", side_effect=replies) as request:
            with patch.dict(os.environ, {"PRUEFSTAND_CONTEXT_ALLOWED_HOSTS": "mcp.example"}, clear=True):
                client = CompanyMcpClient("https://mcp.example/mcp/t/team/p/project", "reader-token")
            result = client.call("skill_search", {"query": "security", "type": "PROMPT"})

        self.assertEqual(result[0]["name"], "security")
        self.assertEqual(request.call_args.kwargs["body"]["method"], "tools/call")
        self.assertEqual(request.call_args.kwargs["headers"]["Mcp-Session-Id"], "session-1")

    def test_mcp_client_error_handling(self):
        with patch.dict(os.environ, {"PRUEFSTAND_CONTEXT_ALLOWED_HOSTS": "mcp.example"}, clear=True):
            client = CompanyMcpClient("https://mcp.example/mcp", "reader-token")

        with patch("pruefstand.integrations._json_request", return_value=({"error": {"code": -32600}}, {})):
            with self.assertRaisesRegex(IntegrationError, "rejected an MCP request"):
                client._rpc("tools/list")

        with patch("pruefstand.integrations._json_request", return_value=({"not_result": 1}, {})):
            with self.assertRaisesRegex(IntegrationError, "invalid MCP response"):
                client._rpc("tools/list")

        client.initialized = True
        with patch("pruefstand.integrations._json_request", return_value=({"result": {"isError": True}}, {})):
            with self.assertRaisesRegex(IntegrationError, "tool call failed"):
                client.call("skill_search", {"query": "test"})


class HttpTransportTests(unittest.TestCase):
    def test_no_redirect_blocks_following(self):
        handler = _NoRedirect()
        result = handler.redirect_request(None, None, 302, "Found", {}, "https://redirected.example")
        self.assertIsNone(result)

    def test_http_error_redacts_sensitive_url_and_headers(self):
        with patch("urllib.request.build_opener") as mock_opener:
            mock_open = MagicMock()
            mock_open.side_effect = urllib.error.HTTPError(
                url="https://secret-token@gitlab.example/api", code=403, msg="Forbidden",
                hdrs={"Private-Token": "secret"}, fp=None
            )
            mock_opener.return_value.open = mock_open

            with self.assertRaises(IntegrationError) as ctx:
                _json_request("https://gitlab.example/api")
            self.assertEqual(str(ctx.exception), "remote service returned HTTP 403")
            self.assertNotIn("secret-token", str(ctx.exception))

    def test_timeout_and_network_error_reporting(self):
        with patch("urllib.request.build_opener") as mock_opener:
            mock_open = MagicMock()
            mock_open.side_effect = TimeoutError("Timed out")
            mock_opener.return_value.open = mock_open

            with self.assertRaises(IntegrationError) as ctx:
                _json_request("https://gitlab.example/api")
            self.assertIn("remote service unavailable (TimeoutError)", str(ctx.exception))


class ModelGuardTests(unittest.TestCase):
    def test_model_needs_source_approval_before_loading_context(self):
        diff = """diff --git a/src/a.py b/src/a.py
--- a/src/a.py
+++ b/src/a.py
@@ -0,0 +1 @@
+value = None
"""
        with patch.dict(os.environ, {"PRUEFSTAND_LLM_ENABLED": "true"}, clear=True), \
             patch("pruefstand.integrations.configured_context") as context, \
             patch("pruefstand.integrations._json_request") as request:
            with self.assertRaisesRegex(IntegrationError, "explicit source-code processing authorization"):
                run_configured_review(diff, project="team/repo", commit_sha="abcdef012345")
        context.assert_not_called()
        request.assert_not_called()

    def test_secret_in_diff_blocks_model_and_context_loading(self):
        diff = """diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -0,0 +1 @@
+api_key = \"synthetic-secret-value-123\"
"""
        with patch.dict(os.environ, {"PRUEFSTAND_LLM_ENABLED": "true",
                                     "PRUEFSTAND_LLM_ALLOW_SOURCE": "true"}, clear=True), \
             patch("pruefstand.integrations.configured_context") as context, \
             patch("pruefstand.integrations._json_request") as request:
            result = run_configured_review(diff, project="team/repo", commit_sha="abcdef012345")

        self.assertEqual(len(result["findings"]), 1)
        context.assert_not_called()
        request.assert_not_called()

    def test_guard_checks_removed_and_context_lines(self):
        self.assertTrue(contains_secret_indicators('-password = "old-secret-value-123"\n'))
        self.assertTrue(contains_secret_indicators('payment_token = "synthetic-long-secret-123"\n'))
        self.assertFalse(contains_secret_indicators("public = True\n"))

    def test_model_report_must_point_to_added_file_and_line(self):
        valid = {
            "schema_version": 2, "project": "team/repo", "commit_sha": "abcdef012345", "rule_version": "r1",
            "findings": [{"id": "F-1", "rule_id": "rule-1", "file": "src/a.py", "line": 1,
                          "category": "bug", "severity": "medium", "confidence": 0.7,
                          "title": "Possible issue", "explanation": "Check the value.",
                          "evidence": "Added line uses the value.", "status": "open"}],
        }
        api_response = {"choices": [{"message": {"content": json.dumps(valid)}}]}
        diff = """diff --git a/src/a.py b/src/a.py
--- a/src/a.py
+++ b/src/a.py
@@ -0,0 +1 @@
+value = None
"""
        with patch.dict(os.environ, {"PRUEFSTAND_LLM_ALLOW_SOURCE": "true"}, clear=True), \
             patch("pruefstand.integrations._json_request", return_value=(api_response, {})):
            result = review_with_openai_compatible_model(
                diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1", context=[],
                base_url="https://model.example/v1", api_key="test-key", model="test-model")
        self.assertEqual(result["findings"][0]["line"], 1)

        valid["findings"][0]["file"] = "src/other.py"
        api_response = {"choices": [{"message": {"content": json.dumps(valid)}}]}
        with patch.dict(os.environ, {"PRUEFSTAND_LLM_ALLOW_SOURCE": "true"}, clear=True), \
             patch("pruefstand.integrations._json_request", return_value=(api_response, {})):
            with self.assertRaisesRegex(IntegrationError, "not an added line"):
                review_with_openai_compatible_model(
                    diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1", context=[],
                    base_url="https://model.example/v1", api_key="test-key", model="test-model")

        valid["findings"][0]["file"] = "src/a.py"
        valid["findings"][0]["line"] = 2
        api_response = {"choices": [{"message": {"content": json.dumps(valid)}}]}
        with patch.dict(os.environ, {"PRUEFSTAND_LLM_ALLOW_SOURCE": "true"}, clear=True), \
             patch("pruefstand.integrations._json_request", return_value=(api_response, {})):
            with self.assertRaisesRegex(IntegrationError, "not an added line"):
                review_with_openai_compatible_model(
                    diff, project="team/repo", commit_sha="abcdef012345", rule_version="r1", context=[],
                    base_url="https://model.example/v1", api_key="test-key", model="test-model")


if __name__ == "__main__":
    unittest.main()
