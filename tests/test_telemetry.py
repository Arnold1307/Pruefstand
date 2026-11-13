"""WS-02 T7: optional OTel / W3C TRACEPARENT for Prüfstand CLI handoff."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.request import Request

from pruefstand import handoff as handoff_mod
from pruefstand import telemetry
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
from pruefstand.telemetry import (
    cli_span,
    current_trace_id,
    current_traceparent,
    format_traceparent,
    inject_trace_headers,
    otel_available,
    parse_traceparent,
    propagate_trace_on_requests,
    resolve_traceparent,
    set_otel_modules,
)


def _header(req: Request, name: str) -> str | None:
    for key, value in req.header_items():
        if key.lower() == name.lower():
            return value
    return None


class _FakeSpanContext:
    def __init__(self, trace_id: int, span_id: int) -> None:
        self.trace_id = trace_id
        self.span_id = span_id


class _FakeSpan:
    def __init__(self, trace_id: int, span_id: int) -> None:
        self._ctx = _FakeSpanContext(trace_id, span_id)
        self.ended = False

    def get_span_context(self) -> _FakeSpanContext:
        return self._ctx

    def end(self) -> None:
        self.ended = True


class _FakeTracer:
    def __init__(self) -> None:
        self.spans: list[_FakeSpan] = []

    def start_span(self, name: str, context=None) -> _FakeSpan:
        # Derive ids from injected TRACEPARENT via resolve path when parent helpers missing.
        span = _FakeSpan(trace_id=0x11112222333344445555666677778888, span_id=0xAABBCCDDEEFF0011)
        self.spans.append(span)
        return span


class _FakeTraceApi:
    def __init__(self) -> None:
        self.tracer = _FakeTracer()
        self.provider = object()

    def get_tracer(self, name: str) -> _FakeTracer:
        return self.tracer

    def get_tracer_provider(self) -> object:
        return self.provider

    def set_tracer_provider(self, provider) -> None:
        self.provider = provider


class TelemetryUnitTests(unittest.TestCase):
    def tearDown(self) -> None:
        set_otel_modules(None)
        telemetry._current_traceparent = None

    def test_import_and_cli_span_without_otel_package(self) -> None:
        set_otel_modules(None)
        # Force the real import path: clear injection and ensure missing package is ok.
        with patch.dict("sys.modules", {"opentelemetry": None, "opentelemetry.trace": None}):
            # otel_available may still be True if packages are installed; span must not raise either way.
            with cli_span("unit-run", env={}) as tp:
                parsed = parse_traceparent(tp)
                self.assertEqual(len(parsed["trace_id"]), 32)
                self.assertEqual(len(parsed["span_id"]), 16)
                self.assertEqual(current_traceparent(), tp)
                self.assertEqual(inject_trace_headers({})["traceparent"], tp)
            self.assertIsNone(current_traceparent())

    def test_traceparent_env_keeps_same_trace_id(self) -> None:
        set_otel_modules(None)
        incoming_trace = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        incoming_span = "bbbbbbbbbbbbbbbb"
        env = {"TRACEPARENT": f"00-{incoming_trace}-{incoming_span}-01"}
        with cli_span("unit-run", env=env) as tp:
            self.assertEqual(parse_traceparent(tp)["trace_id"], incoming_trace)
            self.assertEqual(current_trace_id(), incoming_trace)
            # Child span id differs from the incoming parent span.
            self.assertNotEqual(parse_traceparent(tp)["span_id"], incoming_span)

    def test_parse_and_format_roundtrip(self) -> None:
        value = format_traceparent("a" * 32, "b" * 16, "01")
        self.assertEqual(value, f"00-{'a' * 32}-{'b' * 16}-01")
        self.assertEqual(parse_traceparent(value)["trace_id"], "a" * 32)
        self.assertEqual(parse_traceparent("not-a-trace"), {})

    def test_resolve_creates_new_when_env_empty(self) -> None:
        tp = resolve_traceparent({})
        parsed = parse_traceparent(tp)
        self.assertEqual(parsed["version"], "00")
        self.assertEqual(len(parsed["trace_id"]), 32)
        self.assertEqual(len(parsed["span_id"]), 16)

    def test_fake_otel_module_starts_span(self) -> None:
        fake = _FakeTraceApi()
        set_otel_modules({"trace": fake})
        self.assertTrue(otel_available())
        with cli_span("fake-run", env={}) as tp:
            self.assertTrue(parse_traceparent(tp))
        self.assertEqual(len(fake.tracer.spans), 1)
        self.assertTrue(fake.tracer.spans[0].ended)

    def test_fake_otel_keeps_incoming_trace_id_when_span_differs(self) -> None:
        fake = _FakeTraceApi()
        set_otel_modules({"trace": fake})
        incoming_trace = "cccccccccccccccccccccccccccccccc"
        env = {"TRACEPARENT": f"00-{incoming_trace}-dddddddddddddddd-01"}
        with cli_span("fake-run", env=env) as tp:
            # Fake span uses another trace_id; stdlib outbound must keep TRACEPARENT's id.
            self.assertEqual(parse_traceparent(tp)["trace_id"], incoming_trace)

    def test_propagate_patches_request_headers(self) -> None:
        set_otel_modules(None)
        env = {"TRACEPARENT": f"00-{'e' * 32}-{'f' * 16}-01"}
        with cli_span("patch-run", env=env):
            with propagate_trace_on_requests(handoff_mod):
                req = handoff_mod.Request(
                    url="http://localhost/api/v1/work/agent-handoff",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                self.assertEqual(parse_traceparent(_header(req, "traceparent"))["trace_id"], "e" * 32)
        # Patch restored.
        self.assertIs(handoff_mod.Request, Request)


class TelemetryHandoffCliTests(unittest.TestCase):
    def tearDown(self) -> None:
        set_otel_modules(None)
        telemetry._current_traceparent = None

    def _valid_report(self) -> dict:
        return {
            "schema_version": 2,
            "project": "core/billing",
            "commit_sha": "0123456789abcdef",
            "rule_version": "v1.2",
            "findings": [],
        }

    @patch("pruefstand.handoff.urlopen")
    def test_cli_sends_traceparent_with_same_trace_id(self, mock_urlopen) -> None:
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.read.return_value = b'{"disposition":"accepted"}'
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        incoming_trace = "0123456789abcdef0123456789abcdef"
        incoming = f"00-{incoming_trace}-fedcba9876543210-01"
        token = "test-handoff-token"

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            output = root / "handoff.json"
            source.write_text(json.dumps(self._valid_report()), encoding="utf-8")
            env = {
                "TRACEPARENT": incoming,
                "PRUEFSTAND_ACTOR_TOKEN": token,
            }
            with patch.dict(os.environ, env, clear=False):
                with patch(
                    "sys.argv",
                    [
                        "pruefstand-handoff",
                        str(source),
                        "--output",
                        str(output),
                        "--deliver-url",
                        "http://localhost:8080",
                    ],
                ):
                    self.assertEqual(handoff_main(), 0)

        mock_urlopen.assert_called_once()
        req = mock_urlopen.call_args[0][0]
        self.assertEqual(_header(req, "X-Actor-Handoff-Token"), token)
        sent = _header(req, "traceparent")
        self.assertIsNotNone(sent)
        self.assertEqual(parse_traceparent(sent)["trace_id"], incoming_trace)

    @patch("pruefstand.handoff.urlopen")
    def test_cli_without_otel_still_delivers(self, mock_urlopen) -> None:
        set_otel_modules(None)
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.read.return_value = b"{}"
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "report.json"
            output = root / "handoff.json"
            source.write_text(json.dumps(self._valid_report()), encoding="utf-8")
            with patch.dict(
                os.environ,
                {"PRUEFSTAND_ACTOR_TOKEN": "tok", "TRACEPARENT": ""},
                clear=False,
            ):
                with patch(
                    "sys.argv",
                    [
                        "pruefstand-handoff",
                        str(source),
                        "--output",
                        str(output),
                        "--deliver-url",
                        "http://localhost:8080",
                    ],
                ):
                    self.assertEqual(handoff_main(), 0)

        req = mock_urlopen.call_args[0][0]
        # New context is still propagated; token path unchanged.
        self.assertEqual(_header(req, "X-Actor-Handoff-Token"), "tok")
        self.assertEqual(len(parse_traceparent(_header(req, "traceparent"))["trace_id"]), 32)


if __name__ == "__main__":
    unittest.main()
