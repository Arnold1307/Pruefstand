import importlib.resources
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from pruefstand.handoff import (
    HandoffDeliveryError,
    create_handoff,
    deliver_handoff,
    normalize_delivery_url,
)
from pruefstand.handoff_cli import main as _handoff_main

_EVENT_ENV = ("PRUEFSTAND_EVENTS_URL", "PRUEFSTAND_EVENTS_TOKEN", "PRUEFSTAND_TENANT_ID")


def handoff_main() -> int:
    """Run the handoff CLI in a scratch directory with event delivery unconfigured.

    Otherwise review.completed would be written to out/events in the repo, or sent
    if the event variables are set in the environment.
    """
    previous = os.getcwd()
    with tempfile.TemporaryDirectory() as scratch, patch.dict(os.environ, {key: "" for key in _EVENT_ENV}):
        os.chdir(scratch)
        try:
            return _handoff_main()
        finally:
            os.chdir(previous)


class HandoffUnitTests(unittest.TestCase):
    def setUp(self):
        self.valid_report = {
            "schema_version": 2,
            "project": "core/billing",
            "commit_sha": "0123456789abcdef",
            "rule_version": "v1.2",
            "findings": [
                {
                    "id": "f-1",
                    "rule_id": "SEC-001",
                    "file": "src/auth.py",
                    "line": 42,
                    "category": "security",
                    "severity": "high",
                    "confidence": 0.9,
                    "title": "Insecure token",
                    "explanation": "Random token generator used",
                    "evidence": "token = random()",
                    "status": "open",
                }
            ],
        }

    def test_create_handoff_structure(self):
        handoff = create_handoff(self.valid_report, task_id="task-42", merge_request_iid="15")
        self.assertEqual(handoff["handoff_version"], 1)
        self.assertEqual(handoff["source"]["project"], "core/billing")
        self.assertEqual(handoff["source"]["commit_sha"], "0123456789abcdef")
        self.assertEqual(handoff["source"]["task_id"], "task-42")
        self.assertEqual(handoff["source"]["merge_request_iid"], "15")
        self.assertEqual(handoff["delivery"]["status"], "prepared")
        self.assertIs(handoff["delivery"]["human_review_required"], True)
        self.assertNotIn("delivered_at", handoff["delivery"])
        self.assertRegex(handoff["handoff_id"], r"^[a-f0-9]{64}$")

    def test_create_handoff_invalid_mr_iid_raises(self):
        with self.assertRaises(ValueError):
            create_handoff(self.valid_report, merge_request_iid="invalid")

    def test_merge_commit_goes_to_source_and_into_handoff_id(self):
        plain = create_handoff(self.valid_report, task_id="task-42")
        linked = create_handoff(self.valid_report, task_id="task-42", merge_commit="abc1234")
        self.assertEqual(linked["source"]["merge_commit"], "abc1234")
        self.assertNotIn("merge_commit", plain["source"])
        self.assertNotEqual(linked["handoff_id"], plain["handoff_id"])

    def test_handoff_id_without_merge_commit_is_unchanged(self):
        handoff = create_handoff(self.valid_report, task_id="task-42", merge_request_iid="15")
        self.assertEqual(
            handoff["handoff_id"],
            "9abc704430516ac79c3989a6298c0a9af26fb27a5493db42d8bb5e3c793458c1",
        )

    def test_create_handoff_invalid_merge_commit_raises(self):
        for value in ("ABC1234", "abc123", "xyz1234", "", " abc1234", "abc1234 ", "a" * 65):
            with self.subTest(value=value), self.assertRaises(ValueError):
                create_handoff(self.valid_report, merge_commit=value)

    def test_create_handoff_accepts_merge_commit_length_bounds(self):
        for value in ("abc1234", "a" * 64):
            with self.subTest(value=value):
                self.assertEqual(create_handoff(self.valid_report, merge_commit=value)["source"]["merge_commit"], value)

    def test_normalize_delivery_url(self):
        self.assertEqual(
            normalize_delivery_url("http://localhost:8080"),
            "http://localhost:8080/api/v1/work/agent-handoff",
        )
        self.assertEqual(
            normalize_delivery_url("http://localhost:8080/"),
            "http://localhost:8080/api/v1/work/agent-handoff",
        )
        self.assertEqual(
            normalize_delivery_url("https://actor:8080/api/v1/work/agent-handoff"),
            "https://actor:8080/api/v1/work/agent-handoff",
        )
        self.assertEqual(
            normalize_delivery_url("https://actor:8080/api/v1/work/agent-handoff?taskId=xyz"),
            "https://actor:8080/api/v1/work/agent-handoff?taskId=xyz",
        )
        with self.assertRaises(ValueError):
            normalize_delivery_url("   ")
        with self.assertRaises(ValueError):
            normalize_delivery_url("not-a-url")

    @patch("pruefstand.handoff.urlopen")
    def test_deliver_handoff_success(self, mock_urlopen):
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.read.return_value = json.dumps({"status": "received", "findingsCount": 1}).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        handoff = create_handoff(self.valid_report, task_id="task-42")
        result = deliver_handoff(handoff, "http://localhost:8080", token="test-handoff-token")

        self.assertEqual(result["status_code"], 200)
        self.assertEqual(handoff["delivery"]["status"], "delivered")
        self.assertIn("delivered_at", handoff["delivery"])
        self.assertEqual(result["target_url"], "http://localhost:8080/api/v1/work/agent-handoff")

        mock_urlopen.assert_called_once()
        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.full_url, "http://localhost:8080/api/v1/work/agent-handoff")
        self.assertEqual(req.headers.get("Content-type"), "application/json; charset=utf-8")
        self.assertEqual(_header(req, "X-Actor-Handoff-Token"), "test-handoff-token")

    @patch("pruefstand.handoff.urlopen")
    def test_deliver_handoff_http_error(self, mock_urlopen):
        err = HTTPError("http://test", 500, "Internal Server Error", {}, io.BytesIO(b"Server failed"))
        mock_urlopen.side_effect = err

        handoff = create_handoff(self.valid_report)
        with self.assertRaises(HandoffDeliveryError) as ctx:
            deliver_handoff(
                handoff,
                "https://actor:8080",
                sleep=lambda _s: None,
                token="test-handoff-token",
            )
        self.assertIn("HTTP 500", str(ctx.exception))
        self.assertNotIn("Server failed", str(ctx.exception))
        self.assertNotIn("test-handoff-token", str(ctx.exception))
        self.assertNotIn("actor:8080", str(ctx.exception))
        self.assertNotIn("http://", str(ctx.exception))
        self.assertEqual(mock_urlopen.call_count, 3)
        self.assertEqual(handoff["delivery"]["status"], "dead_letter")
        self.assertEqual(handoff["delivery"]["attempts"], 3)

    @patch("pruefstand.handoff.urlopen")
    def test_deliver_handoff_network_error(self, mock_urlopen):
        mock_urlopen.side_effect = URLError("Connection refused")

        handoff = create_handoff(self.valid_report)
        with self.assertRaises(HandoffDeliveryError) as ctx:
            deliver_handoff(
                handoff,
                "https://nonexistent-host:8080",
                sleep=lambda _s: None,
                token="test-handoff-token",
            )
        self.assertIn("Connection refused", str(ctx.exception))
        self.assertNotIn("test-handoff-token", str(ctx.exception))
        self.assertNotIn("nonexistent-host", str(ctx.exception))
        self.assertNotIn("http://", str(ctx.exception))
        self.assertEqual(mock_urlopen.call_count, 3)
        self.assertEqual(handoff["delivery"]["status"], "dead_letter")

    @patch("pruefstand.handoff.urlopen")
    def test_cli_with_deliver_url(self, mock_urlopen):
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.read.return_value = b'{"ok": true}'
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            output = root / "handoff.json"
            source.write_text(json.dumps(self.valid_report), encoding="utf-8")

            with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_TOKEN": "test-handoff-token"}):
                with patch("sys.argv", [
                    "pruefstand-handoff", str(source),
                    "--output", str(output),
                    "--task-id", "task-99",
                    "--deliver-url", "http://localhost:8080",
                ]):
                    self.assertEqual(handoff_main(), 0)

            handoff = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(handoff["delivery"]["status"], "delivered")
            self.assertIn("delivered_at", handoff["delivery"])
            self.assertEqual(handoff["source"]["task_id"], "task-99")

    @patch("pruefstand.handoff.urlopen")
    def test_cli_with_actor_url_flag(self, mock_urlopen):
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.read.return_value = b'{"ok": true}'
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            output = root / "handoff.json"
            source.write_text(json.dumps(self.valid_report), encoding="utf-8")

            with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_TOKEN": "test-handoff-token"}):
                with patch("sys.argv", [
                    "pruefstand-handoff", str(source),
                    "--output", str(output),
                    "--actor-url", "https://actor:8080",
                ]):
                    self.assertEqual(handoff_main(), 0)

            handoff = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(handoff["delivery"]["status"], "delivered")

    @patch("pruefstand.handoff.urlopen")
    def test_cli_with_env_var(self, mock_urlopen):
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.read.return_value = b'{"ok": true}'
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            output = root / "handoff.json"
            source.write_text(json.dumps(self.valid_report), encoding="utf-8")

            with patch.dict(os.environ, {
                "PRUEFSTAND_ACTOR_URL": "https://env-actor:8080",
                "PRUEFSTAND_ACTOR_TOKEN": "test-handoff-token",
            }):
                with patch("sys.argv", ["pruefstand-handoff", str(source), "--output", str(output)]):
                    self.assertEqual(handoff_main(), 0)

            handoff = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(handoff["delivery"]["status"], "delivered")

    @patch("pruefstand.handoff.urlopen")
    def test_cli_fails_when_delivery_errors(self, mock_urlopen):
        mock_urlopen.side_effect = URLError("Network unreachable")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            output = root / "handoff.json"
            source.write_text(json.dumps(self.valid_report), encoding="utf-8")

            stderr = io.StringIO()
            with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_TOKEN": "test-handoff-token"}):
                with patch("sys.argv", [
                    "pruefstand-handoff", str(source),
                    "--output", str(output),
                    "--deliver-url", "http://localhost:8080",
                ]):
                    with patch("sys.stderr", stderr):
                        self.assertEqual(handoff_main(), 2)
            self.assertNotIn("test-handoff-token", stderr.getvalue())
            self.assertNotIn("http://", stderr.getvalue())
            self.assertNotIn("localhost", stderr.getvalue())
            dead = root / "handoff.json.dead-letter.json"
            self.assertTrue(dead.is_file())
            saved = json.loads(dead.read_text(encoding="utf-8"))
            self.assertEqual(saved["delivery"]["status"], "dead_letter")


def _header(req, name: str):
    for key, value in req.header_items():
        if key.lower() == name.lower():
            return value
    return None


def _ok_response(body: dict):
    response = MagicMock()
    response.status = 200
    response.read.return_value = json.dumps(body).encode("utf-8")
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


def _http_error(code: int, body: bytes = b"", url: str = "https://10.1.2.3/secret") -> HTTPError:
    return HTTPError(url, code, "nope", {}, io.BytesIO(body))


class HandoffResilienceTests(unittest.TestCase):
    def setUp(self):
        self.valid_report = {
            "schema_version": 2,
            "project": "core/billing",
            "commit_sha": "0123456789abcdef",
            "rule_version": "v1.2",
            "findings": [
                {
                    "id": "f-1",
                    "rule_id": "SEC-001",
                    "file": "src/auth.py",
                    "line": 42,
                    "category": "security",
                    "severity": "high",
                    "confidence": 0.9,
                    "title": "Insecure token",
                    "explanation": "Random token generator used",
                    "evidence": "token = random()",
                    "status": "open",
                }
            ],
        }

    def test_handoff_id_is_stable_until_the_report_changes(self):
        first = create_handoff(self.valid_report, task_id="task-42", merge_request_iid="15")
        second = create_handoff(json.loads(json.dumps(self.valid_report)), task_id="task-42", merge_request_iid="15")
        self.assertEqual(first["handoff_id"], second["handoff_id"])
        self.assertRegex(first["handoff_id"], r"^[a-f0-9]{64}$")

        changed = json.loads(json.dumps(self.valid_report))
        changed["findings"][0]["title"] = "Changed finding"
        third = create_handoff(changed, task_id="task-42", merge_request_iid="15")
        self.assertNotEqual(first["handoff_id"], third["handoff_id"])

        other_task = create_handoff(self.valid_report, task_id="task-43", merge_request_iid="15")
        self.assertNotEqual(first["handoff_id"], other_task["handoff_id"])

    def test_schema_keeps_strict_delivery_contract(self):
        schema_path = importlib.resources.files("sdlc_contracts") / "schemas" / "agent-handoff.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertIs(schema["additionalProperties"], False)
        self.assertNotIn("handoff_id", schema["required"])
        self.assertEqual(schema["properties"]["handoff_id"]["pattern"], "^[a-f0-9]{64}$")
        delivery = schema["properties"]["delivery"]
        self.assertIs(delivery["additionalProperties"], False)
        self.assertEqual(delivery["properties"]["human_review_required"], {"type": "boolean", "const": True})
        self.assertEqual(
            delivery["properties"]["status"]["enum"],
            ["prepared", "delivered", "rejected", "dead_letter"],
        )
        self.assertEqual(delivery["properties"]["attempts"]["minimum"], 1)
        self.assertIn("reason", delivery["properties"])
        self.assertIn("last_error", delivery["properties"])
        self.assertIn("failed_at", delivery["properties"])
        self.assertEqual(set(delivery["required"]), {"status", "human_review_required"})

    @patch("pruefstand.handoff.urlopen")
    def test_expected_head_sha_mismatch_rejects_without_http(self, mock_urlopen):
        handoff = create_handoff(self.valid_report)
        with self.assertRaises(HandoffDeliveryError):
            deliver_handoff(
                handoff,
                "https://actor.example/hook?token=query-secret",
                expected_head_sha="ffffffffffffffff",
                sleep=lambda _s: None,
                token="fake-token-xyz",
            )
        mock_urlopen.assert_not_called()
        self.assertEqual(handoff["delivery"]["status"], "rejected")
        self.assertEqual(handoff["delivery"]["reason"], "commit_sha_mismatch")

    @patch("pruefstand.handoff.urlopen")
    def test_sha_mismatch_rejects_before_missing_token(self, mock_urlopen):
        handoff = create_handoff(self.valid_report)
        sleeps = []
        with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_TOKEN": ""}):
            with self.assertRaises(HandoffDeliveryError) as ctx:
                deliver_handoff(
                    handoff,
                    "https://actor.example/hook",
                    expected_head_sha="ffffffffffffffff",
                    sleep=lambda delay: sleeps.append(delay),
                    max_attempts=3,
                )
        mock_urlopen.assert_not_called()
        self.assertEqual(sleeps, [])
        self.assertIn("commit_sha_mismatch", str(ctx.exception))
        self.assertNotIn("missing_actor_token", str(ctx.exception))
        self.assertEqual(handoff["delivery"]["status"], "rejected")
        self.assertEqual(handoff["delivery"]["reason"], "commit_sha_mismatch")
        self.assertNotIn("attempts", handoff["delivery"])
        self.assertNotIn("failed_at", handoff["delivery"])
        self.assertNotIn("last_error", handoff["delivery"])

    @patch("pruefstand.handoff.urlopen")
    def test_expected_head_sha_match_is_case_insensitive(self, mock_urlopen):
        mock_urlopen.return_value = _ok_response({"duplicate": True})
        handoff = create_handoff(self.valid_report)
        result = deliver_handoff(
            handoff,
            "http://localhost:8080",
            expected_head_sha="0123456789ABCDEF",
            sleep=lambda _s: None,
            token="test-handoff-token",
        )
        self.assertEqual(result["status_code"], 200)
        self.assertEqual(handoff["delivery"]["status"], "delivered")
        mock_urlopen.assert_called_once()

    @patch("pruefstand.handoff.urlopen")
    def test_retries_503_then_delivers_same_payload(self, mock_urlopen):
        mock_urlopen.side_effect = [
            _http_error(503, b'{"disposition":"retryable","detail":"body-should-not-leak"}'),
            _ok_response({"disposition": "accepted", "duplicate": True}),
        ]
        sleeps = []
        handoff = create_handoff(self.valid_report, task_id="task-42")
        result = deliver_handoff(
            handoff,
            "https://actor.example/hook",
            sleep=lambda delay: sleeps.append(delay),
            token="fake-token-xyz",
        )
        self.assertEqual(sleeps, [0.2])
        self.assertEqual(mock_urlopen.call_count, 2)
        self.assertEqual(result["status_code"], 200)
        self.assertEqual(handoff["delivery"]["status"], "delivered")
        self.assertIn("delivered_at", handoff["delivery"])
        bodies = [call.args[0].data for call in mock_urlopen.call_args_list]
        self.assertEqual(bodies[0], bodies[1])
        sent = json.loads(bodies[0])
        self.assertEqual(sent["handoff_id"], handoff["handoff_id"])
        self.assertEqual(sent["delivery"]["status"], "prepared")
        self.assertNotIn(b"fake-token-xyz", bodies[0])

    @patch("pruefstand.handoff.urlopen")
    def test_retryable_disposition_on_success_status_is_retried(self, mock_urlopen):
        mock_urlopen.side_effect = [
            _ok_response({"disposition": "retryable"}),
            _ok_response({"disposition": "accepted"}),
        ]
        sleeps = []
        handoff = create_handoff(self.valid_report)
        deliver_handoff(
            handoff,
            "https://actor.example/hook",
            sleep=lambda delay: sleeps.append(delay),
            token="test-handoff-token",
        )
        self.assertEqual(sleeps, [0.2])
        self.assertEqual(handoff["delivery"]["status"], "delivered")

    @patch("pruefstand.handoff.urlopen")
    def test_network_error_scrubs_secrets_and_urls(self, mock_urlopen):
        token = "fake-token-xyz"
        mock_urlopen.side_effect = URLError(
            "Bearer live-bearer-token failed for "
            "https://10.1.2.3/hook?token=query-secret&api_key=key-secret "
            "X-Actor-Handoff-Token: fake-token-xyz password=secret-pass"
        )
        handoff = create_handoff(self.valid_report)
        with self.assertRaises(HandoffDeliveryError) as ctx:
            deliver_handoff(
                handoff,
                "https://10.1.2.3/hook?token=query-secret",
                sleep=lambda _s: None,
                token=token,
                max_attempts=1,
            )
        message = str(ctx.exception)
        self.assertEqual(handoff["delivery"]["status"], "dead_letter")
        self.assertIn("[redacted]", message)
        self.assertIn("[url]", message)
        for secret in (token, "live-bearer-token", "query-secret", "key-secret", "secret-pass", "10.1.2.3", "http://", "https://"):
            self.assertNotIn(secret, message)
            self.assertNotIn(secret, handoff["delivery"]["last_error"])

    @patch("pruefstand.handoff.urlopen")
    def test_three_503s_dead_letter_scrubs_token_and_url(self, mock_urlopen):
        token = "fake-token-xyz"
        url = "https://10.1.2.3:8080/api/v1/work/agent-handoff?token=query-secret&api_key=key-secret"
        mock_urlopen.side_effect = [
            _http_error(503, b"response-body-marker Bearer live-bearer-token", url),
            _http_error(503, b"response-body-marker", url),
            _http_error(503, b"response-body-marker", url),
        ]
        sleeps = []
        handoff = create_handoff(self.valid_report)
        with self.assertRaises(HandoffDeliveryError) as ctx:
            deliver_handoff(handoff, url, sleep=lambda delay: sleeps.append(delay), token=token, max_attempts=3)
        self.assertEqual(sleeps, [0.2, 0.5])
        self.assertEqual(mock_urlopen.call_count, 3)
        self.assertEqual(handoff["delivery"]["status"], "dead_letter")
        self.assertEqual(handoff["delivery"]["attempts"], 3)
        self.assertIn("failed_at", handoff["delivery"])
        message = str(ctx.exception)
        last_error = handoff["delivery"]["last_error"]
        self.assertLessEqual(len(last_error), 500)
        self.assertEqual(message, last_error)
        for secret in (token, "query-secret", "key-secret", "live-bearer-token", "response-body-marker", "10.1.2.3", "http://", "https://"):
            self.assertNotIn(secret, message)
            self.assertNotIn(secret, last_error)
        self.assertIsNone(ctx.exception.dead_letter_path)

    @patch("pruefstand.handoff.urlopen")
    def test_cli_dead_letter_file_after_three_503s(self, mock_urlopen):
        token = "fake-token-xyz"
        url = "https://10.1.2.3:8080/api/v1/work/agent-handoff?token=query-secret"
        mock_urlopen.side_effect = [_http_error(503, b"response-body-marker", url) for _ in range(3)]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            output = root / "agent-handoff.json"
            source.write_text(json.dumps(self.valid_report), encoding="utf-8")
            stderr = io.StringIO()
            with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_TOKEN": token}):
                with patch("sys.argv", [
                    "pruefstand-handoff", str(source),
                    "--output", str(output),
                    "--deliver-url", url,
                    "--max-attempts", "3",
                ]):
                    with patch("sys.stderr", stderr):
                        self.assertEqual(handoff_main(), 2)
            dead = root / "agent-handoff.json.dead-letter.json"
            self.assertTrue(dead.is_file())
            self.assertFalse(output.exists())
            saved = json.loads(dead.read_text(encoding="utf-8"))
            self.assertEqual(saved["delivery"]["status"], "dead_letter")
            self.assertEqual(saved["delivery"]["attempts"], 3)
            self.assertRegex(saved["handoff_id"], r"^[a-f0-9]{64}$")
            error_text = stderr.getvalue()
            for secret in (token, "query-secret", "response-body-marker", "10.1.2.3", "http://", "https://"):
                self.assertNotIn(secret, error_text)
                self.assertNotIn(secret, saved["delivery"]["last_error"])
            self.assertEqual(_header(mock_urlopen.call_args_list[0].args[0], "X-Actor-Handoff-Token"), token)
            self.assertNotIn(token.encode("utf-8"), mock_urlopen.call_args_list[0].args[0].data)

    @patch("pruefstand.handoff.urlopen")
    def test_permanent_4xx_is_not_retried_and_writes_no_dead_letter(self, mock_urlopen):
        for code in (422, 404):
            with self.subTest(code=code):
                mock_urlopen.reset_mock()
                mock_urlopen.side_effect = _http_error(
                    code,
                    b'{"disposition":"retryable","detail":"response-body-marker"}',
                )
                sleeps = []
                handoff = create_handoff(self.valid_report)
                with self.assertRaises(HandoffDeliveryError) as ctx:
                    deliver_handoff(
                        handoff,
                        "https://actor.example/missing",
                        sleep=lambda delay: sleeps.append(delay),
                        token="fake-token-xyz",
                        max_attempts=3,
                    )
                self.assertEqual(mock_urlopen.call_count, 1)
                self.assertEqual(sleeps, [])
                self.assertEqual(handoff["delivery"]["status"], "rejected")
                self.assertEqual(handoff["delivery"]["reason"], str(code))
                self.assertNotIn("last_error", handoff["delivery"])
                self.assertNotIn("response-body-marker", str(ctx.exception))
                self.assertNotIn("fake-token-xyz", str(ctx.exception))
                self.assertNotIn("http://", str(ctx.exception))
                self.assertNotIn("actor.example", str(ctx.exception))
                self.assertEqual(_header(mock_urlopen.call_args.args[0], "X-Actor-Handoff-Token"), "fake-token-xyz")

                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    source = root / "report.json"
                    output = root / "handoff.json"
                    source.write_text(json.dumps(self.valid_report), encoding="utf-8")
                    mock_urlopen.reset_mock()
                    mock_urlopen.side_effect = None
                    stderr = io.StringIO()
                    with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_TOKEN": ""}):
                        with patch("sys.argv", [
                            "pruefstand-handoff", str(source),
                            "--output", str(output),
                            "--deliver-url", "https://actor.example/missing",
                        ]):
                            with patch("sys.stderr", stderr):
                                self.assertNotEqual(handoff_main(), 0)
                    error_text = stderr.getvalue()
                    mock_urlopen.assert_not_called()
                    self.assertIn("missing_actor_token", error_text)
                    self.assertNotIn("response-body-marker", error_text)
                    self.assertNotIn("http://", error_text)
                    self.assertNotIn("actor.example", error_text)
                    self.assertFalse((root / "handoff.json.dead-letter.json").exists())
                    self.assertFalse(output.exists())

    @patch("pruefstand.handoff.urlopen")
    def test_env_token_is_sent_when_argument_is_omitted(self, mock_urlopen):
        mock_urlopen.side_effect = _http_error(401, b"response-body-marker")
        handoff = create_handoff(self.valid_report)
        with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_TOKEN": "env-only-token-77"}):
            with self.assertRaises(HandoffDeliveryError) as ctx:
                deliver_handoff(handoff, "https://actor.example/hook", sleep=lambda _s: None, max_attempts=1)
        self.assertEqual(_header(mock_urlopen.call_args.args[0], "X-Actor-Handoff-Token"), "env-only-token-77")
        self.assertNotIn("env-only-token-77", str(ctx.exception))
        self.assertEqual(mock_urlopen.call_count, 1)
        self.assertEqual(handoff["delivery"]["status"], "rejected")
        self.assertEqual(handoff["delivery"]["reason"], "401")

    @patch("pruefstand.handoff.urlopen")
    def test_empty_token_argument_does_not_read_env(self, mock_urlopen):
        handoff = create_handoff(self.valid_report)
        with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_TOKEN": "env-only-token-77"}):
            with self.assertRaises(HandoffDeliveryError) as ctx:
                deliver_handoff(handoff, "http://localhost:8080", token="", sleep=lambda _s: None)
        mock_urlopen.assert_not_called()
        sent_tokens = [
            _header(call.args[0], "X-Actor-Handoff-Token")
            for call in mock_urlopen.call_args_list
        ]
        self.assertNotIn("env-only-token-77", sent_tokens)
        self.assertNotIn("env-only-token-77", str(ctx.exception))
        self.assertNotIn("http://", str(ctx.exception))
        self.assertEqual(handoff["delivery"]["status"], "rejected")
        self.assertEqual(handoff["delivery"]["reason"], "missing_actor_token")
        self.assertNotIn("last_error", handoff["delivery"])

    @patch("pruefstand.handoff.urlopen")
    def test_omitted_token_and_empty_env_rejects_without_http(self, mock_urlopen):
        handoff = create_handoff(self.valid_report)
        sleeps = []
        with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_TOKEN": ""}):
            with self.assertRaises(HandoffDeliveryError) as ctx:
                deliver_handoff(
                    handoff,
                    "https://actor.example/hook",
                    sleep=lambda delay: sleeps.append(delay),
                )
        mock_urlopen.assert_not_called()
        self.assertEqual(sleeps, [])
        self.assertEqual(handoff["delivery"]["status"], "rejected")
        self.assertEqual(handoff["delivery"]["reason"], "missing_actor_token")
        self.assertNotIn("http://", str(ctx.exception))
        self.assertNotIn("actor.example", str(ctx.exception))
        self.assertNotIn("last_error", handoff["delivery"])

    @patch("pruefstand.handoff.urlopen")
    def test_whitespace_token_rejects_without_http(self, mock_urlopen):
        handoff = create_handoff(self.valid_report)
        sleeps = []
        with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_TOKEN": "env-only-token-77"}):
            with self.assertRaises(HandoffDeliveryError) as ctx:
                deliver_handoff(
                    handoff,
                    "https://actor.example/hook",
                    token=" \t ",
                    sleep=lambda delay: sleeps.append(delay),
                    max_attempts=3,
                )
        mock_urlopen.assert_not_called()
        self.assertEqual(sleeps, [])
        sent_tokens = [
            _header(call.args[0], "X-Actor-Handoff-Token")
            for call in mock_urlopen.call_args_list
        ]
        self.assertNotIn("env-only-token-77", sent_tokens)
        self.assertNotIn("env-only-token-77", str(ctx.exception))
        self.assertNotIn("http://", str(ctx.exception))
        self.assertEqual(handoff["delivery"]["status"], "rejected")
        self.assertEqual(handoff["delivery"]["reason"], "missing_actor_token")
        self.assertNotIn("attempts", handoff["delivery"])
        self.assertNotIn("failed_at", handoff["delivery"])

    def test_cli_without_delivery_stays_prepared(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            output = root / "handoff.json"
            source.write_text(json.dumps(self.valid_report), encoding="utf-8")
            with patch.dict(os.environ, {"PRUEFSTAND_ACTOR_URL": "", "PRUEFSTAND_ACTOR_TOKEN": ""}):
                with patch("sys.argv", ["pruefstand-handoff", str(source), "--output", str(output), "--expected-head-sha", "fff"]):
                    self.assertEqual(handoff_main(), 0)
            handoff = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(handoff["delivery"]["status"], "prepared")
            self.assertFalse((root / "handoff.json.dead-letter.json").exists())

    @patch("pruefstand.handoff.urlopen")
    def test_cli_sha_mismatch_writes_no_dead_letter(self, mock_urlopen):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            output = root / "handoff.json"
            source.write_text(json.dumps(self.valid_report), encoding="utf-8")
            stderr = io.StringIO()
            with patch("sys.argv", [
                "pruefstand-handoff", str(source),
                "--output", str(output),
                "--deliver-url", "https://actor.example/hook?token=query-secret",
                "--expected-head-sha", "ffffffffffffffff",
            ]):
                with patch("sys.stderr", stderr):
                    self.assertEqual(handoff_main(), 2)
            mock_urlopen.assert_not_called()
            self.assertFalse((root / "handoff.json.dead-letter.json").exists())
            self.assertNotIn("query-secret", stderr.getvalue())
            self.assertNotIn("http://", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
