"""Optional OpenTelemetry for Prüfstand CLI runs (W3C traceparent).

Without the optional ``pruefstand[otel]`` extra the module stays importable:
stdlib W3C context only, no exporter, no exception. With the SDK installed a
real span is created per CLI run and can be exported via OTLP.
"""

from __future__ import annotations

import os
import re
import secrets
from contextlib import contextmanager
from typing import Any, Iterator, Mapping

# W3C traceparent: version-trace_id-parent_id-flags
_TRACEPARENT_RE = re.compile(
    r"^[\t ]*([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})[\t ]*$",
    re.IGNORECASE,
)

_SERVICE_NAME = "pruefstand"
_current_traceparent: str | None = None
_otel_modules: dict[str, Any] | None = None


def otel_available() -> bool:
    """Return True when the optional OpenTelemetry packages can be imported."""
    try:
        _resolve_otel()
    except ImportError:
        return False
    return True


def set_otel_modules(modules: Mapping[str, Any] | None) -> None:
    """Inject or clear OpenTelemetry modules (tests / fake SDK).

    Expected keys when injecting: ``trace`` (API), optionally ``TracerProvider``,
    ``BatchSpanProcessor``, ``OTLPSpanExporter``, ``Resource``.
    """
    global _otel_modules
    _otel_modules = dict(modules) if modules is not None else None


def _resolve_otel() -> dict[str, Any]:
    if _otel_modules is not None:
        if "trace" not in _otel_modules:
            raise ImportError("injected otel modules missing 'trace'")
        return _otel_modules
    from opentelemetry import trace  # type: ignore[import-not-found]

    modules: dict[str, Any] = {"trace": trace}
    try:
        from opentelemetry.sdk.resources import Resource  # type: ignore[import-not-found]
        from opentelemetry.sdk.trace import TracerProvider  # type: ignore[import-not-found]
        from opentelemetry.sdk.trace.export import (  # type: ignore[import-not-found]
            BatchSpanProcessor,
            SimpleSpanProcessor,
        )

        modules["Resource"] = Resource
        modules["TracerProvider"] = TracerProvider
        modules["BatchSpanProcessor"] = BatchSpanProcessor
        modules["SimpleSpanProcessor"] = SimpleSpanProcessor
    except ImportError:
        pass
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (  # type: ignore[import-not-found]
            OTLPSpanExporter,
        )

        modules["OTLPSpanExporter"] = OTLPSpanExporter
    except ImportError:
        pass
    return modules


def parse_traceparent(value: str | None) -> dict[str, str]:
    """Parse a W3C ``traceparent`` value into ``trace_id``, ``span_id``, ``flags``."""
    if not value:
        return {}
    match = _TRACEPARENT_RE.match(value.strip())
    if not match:
        return {}
    return {
        "version": match.group(1).lower(),
        "trace_id": match.group(2).lower(),
        "span_id": match.group(3).lower(),
        "flags": match.group(4).lower(),
    }


def format_traceparent(trace_id: str, span_id: str, flags: str = "01") -> str:
    """Build a W3C ``traceparent`` header value (version 00)."""
    return f"00-{trace_id.lower()}-{span_id.lower()}-{flags.lower()}"


def _new_span_id() -> str:
    return secrets.token_hex(8)


def _new_trace_id() -> str:
    return secrets.token_hex(16)


def resolve_traceparent(env: Mapping[str, str] | None = None) -> str:
    """Read ``TRACEPARENT`` from the environment or create a new context."""
    source = os.environ if env is None else env
    raw = source.get("TRACEPARENT") or source.get("traceparent") or ""
    parsed = parse_traceparent(raw)
    if parsed.get("trace_id") and parsed.get("span_id"):
        # Continue the incoming trace with a new child span id for this run.
        return format_traceparent(parsed["trace_id"], _new_span_id(), parsed.get("flags") or "01")
    return format_traceparent(_new_trace_id(), _new_span_id(), "01")


def current_traceparent() -> str | None:
    """Outbound ``traceparent`` for the active CLI span, if any."""
    return _current_traceparent


def current_trace_id() -> str | None:
    """``trace_id`` of the active CLI span, if any."""
    parsed = parse_traceparent(_current_traceparent)
    return parsed.get("trace_id")


def inject_trace_headers(headers: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a copy of ``headers`` with ``traceparent`` set when a span is active."""
    out = dict(headers or {})
    tp = _current_traceparent
    if tp:
        out.setdefault("traceparent", tp)
    return out


def _ensure_tracer_provider(otel: dict[str, Any]) -> Any:
    trace_api = otel["trace"]
    provider = trace_api.get_tracer_provider()
    # Default SDK proxy has no real provider until set; fake injects may already set one.
    getter = getattr(provider, "get_tracer", None)
    if getter is not None and type(provider).__name__ != "ProxyTracerProvider":
        return provider
    tracer_provider_cls = otel.get("TracerProvider")
    if tracer_provider_cls is None:
        return provider
    resource_cls = otel.get("Resource")
    if resource_cls is not None:
        resource = resource_cls.create({"service.name": _SERVICE_NAME})
        provider = tracer_provider_cls(resource=resource)
    else:
        provider = tracer_provider_cls()
    exporter_cls = otel.get("OTLPSpanExporter")
    processor_cls = otel.get("SimpleSpanProcessor") or otel.get("BatchSpanProcessor")
    endpoint = (os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or "").strip()
    if exporter_cls is not None and processor_cls is not None and endpoint:
        exporter = exporter_cls()
        provider.add_span_processor(processor_cls(exporter))
    trace_api.set_tracer_provider(provider)
    return provider


@contextmanager
def cli_span(name: str = "pruefstand-cli", *, env: Mapping[str, str] | None = None) -> Iterator[str]:
    """Open one span for a CLI run; yield the outbound ``traceparent`` value.

    Always maintains a stdlib W3C context. When OpenTelemetry is available a
    matching SDK span is started; missing packages never raise.
    """
    global _current_traceparent
    previous = _current_traceparent
    outbound = resolve_traceparent(env)
    _current_traceparent = outbound
    span = None
    otel = None
    try:
        otel = _resolve_otel()
    except ImportError:
        otel = None
    try:
        if otel is not None:
            trace_api = otel["trace"]
            _ensure_tracer_provider(otel)
            tracer = trace_api.get_tracer(_SERVICE_NAME)
            parent_ctx = None
            raw_in = (env if env is not None else os.environ).get("TRACEPARENT") or ""
            incoming = parse_traceparent(raw_in)
            if incoming.get("trace_id") and incoming.get("span_id"):
                try:
                    from opentelemetry.trace import (  # type: ignore[import-not-found]
                        NonRecordingSpan,
                        SpanContext,
                        TraceFlags,
                        set_span_in_context,
                    )

                    flags = int(incoming.get("flags") or "01", 16)
                    sc = SpanContext(
                        trace_id=int(incoming["trace_id"], 16),
                        span_id=int(incoming["span_id"], 16),
                        is_remote=True,
                        trace_flags=TraceFlags(flags),
                    )
                    parent_ctx = set_span_in_context(NonRecordingSpan(sc))
                except Exception:
                    # Injected fakes may omit SpanContext helpers; still start a local span.
                    parent_ctx = None
            if parent_ctx is not None:
                span = tracer.start_span(name, context=parent_ctx)
            else:
                span = tracer.start_span(name)
            # Align outbound header with the SDK span when it continues the same trace.
            try:
                sc = span.get_span_context()
                trace_id = f"{sc.trace_id:032x}"
                span_id = f"{sc.span_id:016x}"
                if sc.trace_id != 0 and len(trace_id) == 32 and len(span_id) == 16:
                    if not incoming.get("trace_id") or trace_id == incoming["trace_id"]:
                        outbound = format_traceparent(trace_id, span_id)
                        _current_traceparent = outbound
            except Exception:
                pass
            use_span = getattr(trace_api, "use_span", None)
            if use_span is not None:
                with use_span(span, end_on_exit=True):
                    yield outbound
                span = None
                return
        yield outbound
    finally:
        if span is not None:
            try:
                span.end()
            except Exception:
                pass
        _current_traceparent = previous


@contextmanager
def propagate_trace_on_requests(request_owner: Any) -> Iterator[None]:
    """Patch ``request_owner.Request`` so constructed requests get ``traceparent``.

    Used by ``handoff_cli`` so ``deliver_handoff`` (unchanged) forwards the
    active CLI span without altering token/SHA logic in ``handoff.py``.
    """
    original = request_owner.Request

    class TracingRequest(original):  # type: ignore[valid-type,misc]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            headers = dict(kwargs.get("headers") or {})
            tp = current_traceparent()
            if tp:
                headers.setdefault("traceparent", tp)
            kwargs["headers"] = headers
            super().__init__(*args, **kwargs)

    request_owner.Request = TracingRequest
    try:
        yield
    finally:
        request_owner.Request = original
