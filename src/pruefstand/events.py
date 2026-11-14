"""Emit the sdlc-event/v1 envelope for a completed Prüfstand review.

The event goes to company-mcp (``POST /api/v1/events``) when an endpoint and
credentials are configured. If it is not configured, or delivery fails, the
envelope is written to ``out/events/<event_id>.json`` instead. Neither case
aborts the review. Tokens are read from the environment only and never logged.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .telemetry import current_trace_id

EVENT_TYPE = "review.completed"
STARTED_EVENT_TYPE = "review.started"
FAILED_EVENT_TYPE = "review.failed"
EVENT_SOURCE = {"system": "pruefstand", "instance": "pruefstand-cli"}
EVENTS_PATH = "/api/v1/events"
DEFAULT_EVENTS_DIR = Path("out") / "events"
ENV_URL = "PRUEFSTAND_EVENTS_URL"
ENV_TOKEN = "PRUEFSTAND_EVENTS_TOKEN"
ENV_TENANT = "PRUEFSTAND_TENANT_ID"
_SEVERITIES = ("critical", "high", "medium", "low", "info")
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
_TIMEOUT_SECONDS = 5.0

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EventDelivery:
    """Outcome of one emit: ``sent``, ``stored`` (file written) or ``lost`` (neither possible)."""

    status: str
    event_id: str
    path: Path | None


def report_sha256(report: Mapping[str, Any]) -> str:
    canonical = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _optional_ref(value: str | None) -> str | None:
    text = (value or "").strip()
    return text or None


def build_review_completed_event(
    report: Mapping[str, Any],
    *,
    run_id: str | None = None,
    task_ref: str | None = None,
    merge_commit: str | None = None,
) -> dict[str, Any]:
    """Build the sdlc-event/v1 envelope for a validated, normalized report.

    ``task_ref`` and ``merge_commit`` link the review to its task and merge. They are
    written only when known; an unknown or blank value leaves the key out entirely.
    """
    by_severity = {severity: 0 for severity in _SEVERITIES}
    for finding in report["findings"]:
        by_severity[finding["severity"]] += 1
    payload: dict[str, Any] = {
        "run_id": run_id or str(uuid.uuid4()),
        "project": report["project"],
        "commit_sha": report["commit_sha"],
        "rule_version": report["rule_version"],
        "findings_total": len(report["findings"]),
        "findings_by_severity": by_severity,
        "report_sha256": report_sha256(report),
    }
    for key, value in (("task_ref", _optional_ref(task_ref)), ("merge_commit", _optional_ref(merge_commit))):
        if value is not None:
            payload[key] = value
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": EVENT_TYPE,
        "occurred_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "trace_id": current_trace_id() or secrets.token_hex(16),
        "source": dict(EVENT_SOURCE),
        "payload": payload,
    }


def _build_lifecycle_event(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "occurred_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "trace_id": current_trace_id() or secrets.token_hex(16),
        "source": dict(EVENT_SOURCE),
        "payload": payload,
    }


def build_review_started_event(run_id: str) -> dict[str, Any]:
    return _build_lifecycle_event(STARTED_EVENT_TYPE, {"run_id": run_id})


def build_review_failed_event(run_id: str, failure_code: str) -> dict[str, Any]:
    return _build_lifecycle_event(FAILED_EVENT_TYPE, {"run_id": run_id, "failure_code": failure_code})


def _events_endpoint(url: str) -> str | None:
    """Return the full events URL, or None if the URL is unusable.

    Plain http is accepted only for loopback hosts, so the token never travels
    unencrypted to a remote host.
    """
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        return None
    if parsed.scheme == "http" and parsed.hostname not in _LOOPBACK_HOSTS:
        return None
    path = parsed.path.rstrip("/")
    if not path.endswith(EVENTS_PATH):
        path = f"{path}{EVENTS_PATH}"
    return parsed._replace(path=path).geturl()


def _post(endpoint: str, body: bytes, token: str, tenant: str) -> None:
    request = Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Company-Mcp-Token": token,
            "X-SDLC-Tenant-Id": tenant,
        },
    )
    with urlopen(request, timeout=_TIMEOUT_SECONDS):
        pass


def _store(event: dict[str, Any], events_dir: Path, *, reason: str, level: int) -> EventDelivery:
    event_id = event["event_id"]
    path = Path(events_dir) / f"{event_id}.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(event, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        logger.error("%s %s not stored (%s): %s", event['event_type'], event_id, reason, type(exc).__name__)
        return EventDelivery("lost", event_id, None)
    logger.log(level, "%s %s stored at %s (%s)", event['event_type'], event_id, path, reason)
    return EventDelivery("stored", event_id, path)


def emit_review_completed(
    report: Mapping[str, Any],
    *,
    environ: Mapping[str, str] | None = None,
    events_dir: Path = DEFAULT_EVENTS_DIR,
    run_id: str | None = None,
    task_ref: str | None = None,
    merge_commit: str | None = None,
) -> EventDelivery:
    """Send the review.completed event, or store it as a file if that is not possible."""
    event = build_review_completed_event(report, run_id=run_id, task_ref=task_ref, merge_commit=merge_commit)
    return _emit_event(event, environ=environ, events_dir=events_dir)


def emit_review_started(
    run_id: str, *, environ: Mapping[str, str] | None = None, events_dir: Path = DEFAULT_EVENTS_DIR
) -> EventDelivery:
    return _emit_event(build_review_started_event(run_id), environ=environ, events_dir=events_dir)


def emit_review_failed(
    run_id: str,
    failure_code: str,
    *,
    environ: Mapping[str, str] | None = None,
    events_dir: Path = DEFAULT_EVENTS_DIR,
) -> EventDelivery:
    return _emit_event(build_review_failed_event(run_id, failure_code), environ=environ, events_dir=events_dir)


def _emit_event(event: dict[str, Any], *, environ: Mapping[str, str] | None, events_dir: Path) -> EventDelivery:
    env = os.environ if environ is None else environ
    event_id = event["event_id"]

    url = (env.get(ENV_URL) or "").strip()
    if not url:
        return _store(event, events_dir, reason="no events endpoint configured", level=logging.INFO)

    token = (env.get(ENV_TOKEN) or "").strip()
    tenant = (env.get(ENV_TENANT) or "").strip()
    endpoint = _events_endpoint(url)
    if endpoint is None or not token or not tenant:
        return _store(event, events_dir, reason="events endpoint or credentials invalid", level=logging.WARNING)

    body = json.dumps(event, ensure_ascii=False).encode("utf-8")
    try:
        _post(endpoint, body, token, tenant)
    except HTTPError as exc:
        exc.close()
        reason = f"HTTP {exc.code}"
    except (OSError, ValueError) as exc:
        reason = type(exc).__name__
    else:
        logger.info("%s %s sent", event['event_type'], event_id)
        return EventDelivery("sent", event_id, None)

    logger.error("%s %s not delivered (%s)", event['event_type'], event_id, reason)
    return _store(event, events_dir, reason=f"delivery failed: {reason}", level=logging.ERROR)
