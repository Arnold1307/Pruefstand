import hashlib
import json
import os
import re
import socket
import sys
import tempfile
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from pruefstand import handoff_cli
from pruefstand.events import (
    DELIVERY_ATTEMPTS,
    build_review_completed_event,
    emit_review_completed,
    flush_spool,
)
from pruefstand.handoff import create_handoff

ENV_KEYS = ("PRUEFSTAND_EVENTS_URL", "PRUEFSTAND_EVENTS_TOKEN", "PRUEFSTAND_TENANT_ID", "PRUEFSTAND_ACTOR_URL")
TOKEN = "tok-test-not-real"
TENANT = "tenant-a"
TRACE_RE = re.compile(r"^[0-9a-f]{32}$")
EVENT_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
OCCURRED_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})$")


def _finding(finding_id, severity):
    return {
        "id": finding_id,
        "rule_id": "SEC-001",
        "file": "src/auth.py",
        "line": 42,
        "category": "security",
        "severity": severity,
        "confidence": 0.9,
        "title": "Insecure token",
        "explanation": "Random token generator used",
        "evidence": "token = random()",
        "status": "open",
    }


REPORT = {
    "schema_version": 2,
    "project": "core/billing",
    "commit_sha": "0123456789abcdef",
    "rule_version": "v1.2",
    "findings": [
        _finding("f-1", "high"),
        _finding("f-2", "high"),
        _finding("f-3", "medium"),
        _finding("f-4", "info"),
    ],
}


def _assert_envelope(test, event):
    test.assertEqual(
        set(event),
        {"event_id", "event_type", "occurred_at", "trace_id", "source", "payload"},
    )
    test.assertRegex(event["event_id"], EVENT_ID_RE)
    test.assertEqual(uuid.UUID(event["event_id"]).version, 4)
    test.assertEqual(event["event_type"], "review.completed")
    test.assertRegex(event["occurred_at"], OCCURRED_RE)
    test.assertRegex(event["trace_id"], TRACE_RE)
    test.assertEqual(set(event["source"]), {"system", "instance"})
    test.assertIsInstance(event["payload"], dict)


class _FakeEventsServer:
    """Loopback-only HTTP stand-in for company-mcp POST /api/v1/events."""

    def __init__(self, status):
        """``status`` is one code for every request, or a list consumed in order (last one repeats)."""
        self.requests = []
        requests = self.requests
        statuses = list(status) if isinstance(status, (list, tuple)) else [status]

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                requests.append({
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": json.loads(body.decode("utf-8")),
                })
                code = statuses.pop(0) if len(statuses) > 1 else statuses[0]
                payload = b"{}"
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._server.server_close()


def _closed_port_url():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}"


class ReviewEventNotConfiguredTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.events_dir = Path(self._tmp.name) / "out" / "events"

    def tearDown(self):
        self._tmp.cleanup()

    def test_without_endpoint_writes_envelope_file_and_does_not_send(self):
        with patch("pruefstand.events.urlopen") as urlopen:
            result = emit_review_completed(REPORT, environ={}, events_dir=self.events_dir)

        urlopen.assert_not_called()
        self.assertEqual(result.status, "stored")
        expected = self.events_dir / f"{result.event_id}.json"
        self.assertEqual(result.path, expected)
        self.assertTrue(expected.is_file())
        event = json.loads(expected.read_text(encoding="utf-8"))
        self.assertEqual(event["event_id"], result.event_id)
        _assert_envelope(self, event)

    def test_endpoint_without_token_or_tenant_is_not_sent(self):
        environ = {"PRUEFSTAND_EVENTS_URL": "http://127.0.0.1:9", "PRUEFSTAND_EVENTS_TOKEN": TOKEN}
        with patch("pruefstand.events.urlopen") as urlopen, self.assertLogs("pruefstand.events", level="WARNING"):
            result = emit_review_completed(REPORT, environ=environ, events_dir=self.events_dir)

        urlopen.assert_not_called()
        self.assertEqual(result.status, "stored")
        self.assertTrue(result.path.is_file())


class ReviewEventSentTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.events_dir = Path(self._tmp.name) / "out" / "events"

    def tearDown(self):
        self._tmp.cleanup()

    def test_201_sends_envelope_with_headers_and_writes_no_file(self):
        with _FakeEventsServer(201) as server:
            environ = {
                "PRUEFSTAND_EVENTS_URL": server.url,
                "PRUEFSTAND_EVENTS_TOKEN": TOKEN,
                "PRUEFSTAND_TENANT_ID": TENANT,
            }
            result = emit_review_completed(REPORT, environ=environ, events_dir=self.events_dir)

        self.assertEqual(result.status, "sent")
        self.assertIsNone(result.path)
        self.assertFalse(self.events_dir.exists())
        self.assertEqual(len(server.requests), 1)
        request = server.requests[0]
        self.assertEqual(request["path"], "/api/v1/events")
        self.assertEqual(request["headers"]["x-company-mcp-token"], TOKEN)
        self.assertEqual(request["headers"]["x-sdlc-tenant-id"], TENANT)
        self.assertEqual(request["body"]["event_id"], result.event_id)
        _assert_envelope(self, request["body"])


class ReviewEventFailureTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.events_dir = Path(self._tmp.name) / "out" / "events"
        delay = patch("pruefstand.events.RETRY_DELAY_SECONDS", 0)
        delay.start()
        self.addCleanup(delay.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def _environ(self, url):
        return {
            "PRUEFSTAND_EVENTS_URL": url,
            "PRUEFSTAND_EVENTS_TOKEN": TOKEN,
            "PRUEFSTAND_TENANT_ID": TENANT,
        }

    def test_503_stores_file_and_logs_error(self):
        with _FakeEventsServer(503) as server:
            with self.assertLogs("pruefstand.events", level="ERROR") as logs:
                result = emit_review_completed(REPORT, environ=self._environ(server.url), events_dir=self.events_dir)

        self.assertEqual(len(server.requests), DELIVERY_ATTEMPTS)
        self.assertEqual(result.status, "stored")
        self.assertTrue(result.configured)
        self.assertTrue(result.path.is_file())
        self.assertEqual(json.loads(result.path.read_text(encoding="utf-8"))["event_id"], result.event_id)
        joined = "\n".join(logs.output)
        self.assertIn("503", joined)
        self.assertNotIn(TOKEN, joined)

    def test_unreachable_endpoint_stores_file(self):
        with self.assertLogs("pruefstand.events", level="ERROR"):
            result = emit_review_completed(
                REPORT, environ=self._environ(_closed_port_url()), events_dir=self.events_dir
            )

        self.assertEqual(result.status, "stored")
        self.assertTrue(result.configured)
        self.assertTrue(result.path.is_file())

    def test_delivery_succeeds_on_second_attempt_without_storing(self):
        with _FakeEventsServer([503, 201]) as server:
            result = emit_review_completed(REPORT, environ=self._environ(server.url), events_dir=self.events_dir)

        self.assertEqual(result.status, "sent")
        self.assertEqual(len(server.requests), 2)
        self.assertEqual(server.requests[0]["body"]["event_id"], server.requests[1]["body"]["event_id"])
        self.assertFalse(self.events_dir.exists())

    def test_review_run_fails_when_configured_endpoint_stays_down(self):
        with tempfile.TemporaryDirectory() as work, _FakeEventsServer(503) as server:
            work_path = Path(work)
            report_path = work_path / "report.json"
            report_path.write_text(json.dumps(REPORT), encoding="utf-8")
            output = work_path / "handoff.json"
            env = {key: "" for key in ENV_KEYS}
            env.update(self._environ(server.url))
            previous_cwd = os.getcwd()
            os.chdir(work_path)
            try:
                with patch.dict(os.environ, env), patch.object(
                    sys, "argv", ["pruefstand-handoff", str(report_path), "--output", str(output)]
                ), self.assertLogs("pruefstand.events", level="ERROR"):
                    exit_code = handoff_cli.main()
                stored = [json.loads(path.read_text(encoding="utf-8")) for path in (work_path / "out" / "events").glob("*.json")]
            finally:
                os.chdir(previous_cwd)

            self.assertEqual(exit_code, 2)
            self.assertEqual(len(server.requests), 2 * DELIVERY_ATTEMPTS)
            self.assertEqual({event["event_type"] for event in stored}, {"review.started", "review.completed"})
            self.assertEqual(len({event["payload"]["run_id"] for event in stored}), 1)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), create_handoff(REPORT))

    def test_spool_from_earlier_run_is_resent_and_removed(self):
        with tempfile.TemporaryDirectory() as work:
            events_dir = Path(work) / "out" / "events"
            with patch("pruefstand.events.RETRY_DELAY_SECONDS", 0):
                first = emit_review_completed(REPORT, environ=self._environ(_closed_port_url()), events_dir=events_dir)
            self.assertTrue(first.path.is_file())

            with _FakeEventsServer(201) as server:
                pending = flush_spool(environ=self._environ(server.url), events_dir=events_dir)

            self.assertEqual(pending, 0)
            self.assertFalse(first.path.exists())
            self.assertEqual([request["body"]["event_id"] for request in server.requests], [first.event_id])

    def test_spool_stays_when_still_undeliverable(self):
        with tempfile.TemporaryDirectory() as work:
            events_dir = Path(work) / "out" / "events"
            with patch("pruefstand.events.RETRY_DELAY_SECONDS", 0):
                first = emit_review_completed(REPORT, environ=self._environ(_closed_port_url()), events_dir=events_dir)

            with self.assertLogs("pruefstand.events", level="ERROR"):
                pending = flush_spool(environ=self._environ(_closed_port_url()), events_dir=events_dir)

            self.assertEqual(pending, 1)
            self.assertTrue(first.path.is_file())

    def test_flush_without_endpoint_reports_pending_and_sends_nothing(self):
        with tempfile.TemporaryDirectory() as work:
            events_dir = Path(work) / "out" / "events"
            emit_review_completed(REPORT, environ={}, events_dir=events_dir)

            with patch("pruefstand.events.urlopen") as urlopen:
                pending = flush_spool(environ={}, events_dir=events_dir)

            urlopen.assert_not_called()
            self.assertEqual(pending, 1)
            self.assertEqual(len(list(events_dir.glob("*.json"))), 1)

    def test_invalid_report_emits_started_and_failed_with_same_run_id(self):
        with tempfile.TemporaryDirectory() as work:
            work_path = Path(work)
            report_path = work_path / "report.json"
            report_path.write_text("not json", encoding="utf-8")
            output = work_path / "handoff.json"
            previous_cwd = os.getcwd()
            os.chdir(work_path)
            try:
                env = {key: "" for key in ENV_KEYS}
                with patch.dict(os.environ, env), patch.object(
                    sys, "argv", ["pruefstand-handoff", str(report_path), "--output", str(output)]
                ):
                    self.assertEqual(handoff_cli.main(), 2)
                stored = [json.loads(path.read_text(encoding="utf-8")) for path in (work_path / "out" / "events").glob("*.json")]
            finally:
                os.chdir(previous_cwd)

        self.assertEqual({event["event_type"] for event in stored}, {"review.started", "review.failed"})
        self.assertEqual(len({event["payload"]["run_id"] for event in stored}), 1)
        failed = next(event for event in stored if event["event_type"] == "review.failed")
        self.assertEqual(failed["payload"]["failure_code"], "REPORT_INVALID")


class ReviewEventContentTests(unittest.TestCase):
    def setUp(self):
        self.report = create_handoff(REPORT)["report"]

    def test_trace_id_is_32_lowercase_hex(self):
        event = build_review_completed_event(self.report)
        self.assertRegex(event["trace_id"], TRACE_RE)

    def test_event_id_is_uuid(self):
        event = build_review_completed_event(self.report)
        self.assertRegex(event["event_id"], EVENT_ID_RE)
        self.assertEqual(str(uuid.UUID(event["event_id"])), event["event_id"])

    def test_payload_counts_findings_per_severity(self):
        payload = build_review_completed_event(self.report)["payload"]
        self.assertEqual(payload["findings_total"], 4)
        self.assertEqual(
            payload["findings_by_severity"],
            {"critical": 0, "high": 2, "medium": 1, "low": 0, "info": 1},
        )

    def test_payload_contains_report_hash_and_report_fields(self):
        payload = build_review_completed_event(self.report)["payload"]
        canonical = json.dumps(self.report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertEqual(payload["report_sha256"], hashlib.sha256(canonical.encode("utf-8")).hexdigest())
        self.assertEqual(payload["project"], "core/billing")
        self.assertEqual(payload["commit_sha"], "0123456789abcdef")
        self.assertEqual(payload["rule_version"], "v1.2")


class ReviewEventRefTests(unittest.TestCase):
    """task_ref and merge_commit are optional: present when known, absent otherwise (never empty or null)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.events_dir = Path(self._tmp.name) / "out" / "events"
        self.report = create_handoff(REPORT)["report"]

    def tearDown(self):
        self._tmp.cleanup()

    def test_payload_carries_task_ref_and_merge_commit_when_known(self):
        payload = build_review_completed_event(self.report, task_ref="TASK-1", merge_commit="bbbbbbb")["payload"]
        self.assertEqual(payload["task_ref"], "TASK-1")
        self.assertEqual(payload["merge_commit"], "bbbbbbb")

    def test_payload_omits_task_ref_and_merge_commit_when_unknown(self):
        for kwargs in ({}, {"task_ref": None, "merge_commit": None}, {"task_ref": "", "merge_commit": "  "}):
            with self.subTest(kwargs=kwargs):
                payload = build_review_completed_event(self.report, **kwargs)["payload"]
                self.assertNotIn("task_ref", payload)
                self.assertNotIn("merge_commit", payload)

    def test_stored_event_carries_refs(self):
        result = emit_review_completed(
            REPORT, environ={}, events_dir=self.events_dir, task_ref="TASK-1", merge_commit="bbbbbbb"
        )
        event = json.loads(result.path.read_text(encoding="utf-8"))
        self.assertEqual(event["payload"]["task_ref"], "TASK-1")
        self.assertEqual(event["payload"]["merge_commit"], "bbbbbbb")

    def _run_cli(self, extra_args):
        """Run the CLI in a scratch directory. Returns (exit code, stored payload or None, handoff or None)."""
        with tempfile.TemporaryDirectory() as work:
            work_path = Path(work)
            report_path = work_path / "report.json"
            report_path.write_text(json.dumps(REPORT), encoding="utf-8")
            env = {key: "" for key in ENV_KEYS}
            previous_cwd = os.getcwd()
            os.chdir(work_path)
            try:
                argv = ["pruefstand-handoff", str(report_path), "--output", str(work_path / "handoff.json"), *extra_args]
                with patch.dict(os.environ, env), patch.object(sys, "argv", argv):
                    code = handoff_cli.main()
                output = work_path / "handoff.json"
                handoff = json.loads(output.read_text(encoding="utf-8")) if output.is_file() else None
                stored = [json.loads(path.read_text(encoding="utf-8")) for path in (work_path / "out" / "events").glob("*.json")]
                completed = [event for event in stored if event["event_type"] == "review.completed"]
                payload = completed[0]["payload"] if len(completed) == 1 else None
                return code, payload, handoff
            finally:
                os.chdir(previous_cwd)

    def test_cli_task_id_becomes_task_ref_and_merge_commit_is_absent(self):
        _, payload, _ = self._run_cli(["--task-id", "TASK-1"])
        self.assertEqual(payload["task_ref"], "TASK-1")
        self.assertNotIn("merge_commit", payload)

    def test_cli_without_task_id_has_no_task_ref(self):
        _, payload, _ = self._run_cli([])
        self.assertNotIn("task_ref", payload)
        self.assertNotIn("merge_commit", payload)

    def test_cli_merge_commit_reaches_handoff_source_and_event(self):
        code, payload, handoff = self._run_cli(["--merge-commit", "abc1234"])
        self.assertEqual(code, 0)
        self.assertEqual(handoff["source"]["merge_commit"], "abc1234")
        self.assertEqual(payload["merge_commit"], "abc1234")
        self.assertNotIn("task_ref", payload)

    def test_cli_without_merge_commit_omits_it_everywhere(self):
        _, payload, handoff = self._run_cli([])
        self.assertNotIn("merge_commit", handoff["source"])
        self.assertNotIn("merge_commit", payload)

    def test_cli_invalid_merge_commit_exits_2_and_writes_nothing(self):
        for value in ("ABC1234", "abc123", "xyz1234", "", "abc1234 "):
            with self.subTest(value=value):
                code, payload, handoff = self._run_cli(["--merge-commit", value])
                self.assertEqual(code, 2)
                self.assertIsNone(payload)
                self.assertIsNone(handoff)


if __name__ == "__main__":
    unittest.main()
