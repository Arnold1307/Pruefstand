"""Core module for creating and delivering agent review handoff artifacts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .report import validate_report

_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
_BACKOFF_SECONDS = (0.2, 0.5)
_MAX_ERROR_CHARS = 500
_MERGE_COMMIT_RE = re.compile(r"[0-9a-f]{7,64}")
_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_BEARER_RE = re.compile(r"Bearer\s+\S+", re.IGNORECASE)
_ACTOR_TOKEN_RE = re.compile(r"(X-Actor-Handoff-Token\s*[:=]\s*)\S+", re.IGNORECASE)
_QUERY_SECRET_RE = re.compile(r"(?i)\b((?:token|api_key|password))=([^&\s#]+)")


class HandoffDeliveryError(RuntimeError):
    """Raised when delivering a handoff payload to an external system fails.

    ``dead_letter_path`` is set by the CLI after it writes the local artifact.
    """

    def __init__(self, message: str, *, dead_letter_path: str | None = None) -> None:
        super().__init__(message)
        self.dead_letter_path = dead_letter_path


def normalize_delivery_url(url: str) -> str:
    """Normalize a base or endpoint URL to the ACTOR agent-handoff endpoint."""
    stripped = url.strip()
    if not stripped:
        raise ValueError("deliver URL must not be empty")

    parsed = urlparse(stripped)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(f"invalid delivery URL: {url}")
    # Only https, or plain http to a loopback host. file:, ftp: and similar schemes are refused.
    if parsed.scheme not in ("https", "http"):
        raise ValueError("deliver URL must use https (or http to localhost)")
    if parsed.scheme == "http" and (parsed.hostname or "") not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("plain http is allowed only for localhost")

    path = parsed.path.rstrip("/")
    if not path.endswith("/api/v1/work/agent-handoff"):
        # Append default path if not explicitly provided
        new_path = f"{path}/api/v1/work/agent-handoff" if path else "/api/v1/work/agent-handoff"
        query_suffix = f"?{parsed.query}" if parsed.query else ""
        return f"{parsed.scheme}://{parsed.netloc}{new_path}{query_suffix}"

    return stripped


def _handoff_id(
    report: dict,
    task_id: str | None,
    merge_request_iid: str | None,
    merge_commit: str | None = None,
) -> str:
    material = {
        "project": report["project"],
        "commit_sha": report["commit_sha"].lower(),
        "task_id": task_id or "",
        "merge_request_iid": merge_request_iid or "",
        "report": report,
    }
    # Added only when given, so handoff_ids without a merge commit stay as they were.
    if merge_commit is not None:
        material["merge_commit"] = merge_commit
    canonical = json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def create_handoff(
    report_data: dict,
    merge_request_iid: str | None = None,
    task_id: str | None = None,
    merge_commit: str | None = None,
) -> dict:
    """Create a validated handoff dictionary from report data."""
    report = validate_report(report_data)

    if merge_request_iid and not re.fullmatch(r"[1-9][0-9]*", merge_request_iid):
        raise ValueError("merge request IID must be a positive integer")
    if merge_commit is not None and not _MERGE_COMMIT_RE.fullmatch(merge_commit):
        raise ValueError("merge commit must be 7 to 64 lowercase hexadecimal characters")

    source = {
        "system": "pruefstand",
        "project": report["project"],
        "commit_sha": report["commit_sha"],
    }
    if merge_request_iid:
        source["merge_request_iid"] = merge_request_iid
    if task_id:
        source["task_id"] = task_id
    if merge_commit is not None:
        source["merge_commit"] = merge_commit

    return {
        "handoff_version": 1,
        "handoff_id": _handoff_id(report, task_id, merge_request_iid, merge_commit),
        "source": source,
        "report": report,
        "delivery": {
            "status": "prepared",
            "human_review_required": True,
        },
    }


def _scrub(text: str, token: str | None = None) -> str:
    """Remove secrets and URLs from a delivery error. Never pass a response body."""
    redacted = text
    if token:
        redacted = redacted.replace(token, "[redacted]")
    redacted = _BEARER_RE.sub("Bearer [redacted]", redacted)
    redacted = _ACTOR_TOKEN_RE.sub(r"\1[redacted]", redacted)
    redacted = _QUERY_SECRET_RE.sub(r"\1=[redacted]", redacted)
    redacted = _URL_RE.sub("[url]", redacted)
    if len(redacted) > _MAX_ERROR_CHARS:
        redacted = redacted[:_MAX_ERROR_CHARS]
    return redacted


def _json_object(raw: bytes | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _read_http_error_body(exc: HTTPError) -> bytes:
    try:
        raw = exc.read()
    except Exception:
        raw = b""
    finally:
        close = getattr(exc, "close", None)
        if close is not None:
            try:
                close()
            except Exception:
                pass
    return raw if isinstance(raw, bytes) else b""


def _network_detail(exc: BaseException) -> str:
    if isinstance(exc, URLError):
        return str(getattr(exc, "reason", exc))
    return str(exc)


def _accepted(status: int, parsed: dict) -> bool:
    if not 200 <= status < 300:
        return False
    if "disposition" not in parsed:
        return True
    return parsed["disposition"] == "accepted"


def _retryable(status: int, parsed: dict) -> bool:
    if status in _RETRYABLE_STATUS:
        return True
    # Other 4xx stay permanent even when the body asks for a retry.
    if parsed.get("disposition") == "retryable" and not (400 <= status < 500):
        return True
    return False


def _raise_rejected(handoff: dict, status: int | None, token: str | None) -> None:
    if status is not None and not (200 <= status < 300):
        reason = str(status)
        detail = f"HTTP {status}"
    else:
        reason = "rejected"
        detail = "rejected"
    handoff["delivery"]["status"] = "rejected"
    handoff["delivery"]["reason"] = reason
    raise HandoffDeliveryError(_scrub(f"handoff delivery rejected: {detail}", token)) from None


def _raise_dead_letter(handoff: dict, attempts: int, detail: str, token: str | None) -> None:
    message = _scrub(f"handoff delivery failed after {attempts} attempts: {detail}", token)
    handoff["delivery"]["status"] = "dead_letter"
    handoff["delivery"]["attempts"] = attempts
    handoff["delivery"]["failed_at"] = datetime.now(timezone.utc).isoformat()
    handoff["delivery"]["last_error"] = message
    raise HandoffDeliveryError(message) from None


def _post_once(req: Request, timeout: float) -> tuple[int | None, dict, BaseException | None]:
    try:
        # Reason: the URL is checked by normalize_delivery_url (https, or http to localhost only).
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
        with urlopen(req, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            raw = response.read()
            if not isinstance(raw, bytes):
                raw = b""
            return int(status), _json_object(raw), None
    except HTTPError as exc:
        return int(exc.code), _json_object(_read_http_error_body(exc)), None
    except (URLError, TimeoutError, OSError) as exc:
        return None, {}, exc


def deliver_handoff(
    handoff: dict,
    deliver_url: str,
    timeout: float = 10.0,
    expected_head_sha: str | None = None,
    max_attempts: int = 3,
    sleep=time.sleep,
    token: str | None = None,
) -> dict:
    """Send handoff JSON to ACTOR. Retry bounded failures, then dead-letter.

    A missing or blank service token is rejected before any HTTP call.
    """
    if expected_head_sha is not None:
        actual = str((handoff.get("source") or {}).get("commit_sha", ""))
        if str(expected_head_sha).lower() != actual.lower():
            handoff["delivery"]["status"] = "rejected"
            handoff["delivery"]["reason"] = "commit_sha_mismatch"
            raise HandoffDeliveryError("handoff delivery rejected: commit_sha_mismatch") from None

    target_url = normalize_delivery_url(deliver_url)
    # An explicit token, including "", does not fall back to the environment.
    resolved_token = token if token is not None else os.environ.get("PRUEFSTAND_ACTOR_TOKEN")
    header_token = resolved_token.strip() if isinstance(resolved_token, str) else ""
    if not header_token:
        handoff["delivery"]["status"] = "rejected"
        handoff["delivery"]["reason"] = "missing_actor_token"
        raise HandoffDeliveryError("handoff delivery rejected: missing_actor_token") from None

    try:
        attempts = int(max_attempts)
    except (TypeError, ValueError):
        attempts = 3
    if attempts < 1:
        attempts = 1

    # Freeze the payload before delivery mutates status, so every try is the same handoff.
    payload = json.dumps(handoff, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        "User-Agent": "pruefstand-dispatcher/1.0",
    }
    if header_token:
        headers["X-Actor-Handoff-Token"] = header_token

    for attempt in range(1, attempts + 1):
        if attempt > 1:
            delay_index = attempt - 2
            delay = _BACKOFF_SECONDS[delay_index] if delay_index < len(_BACKOFF_SECONDS) else _BACKOFF_SECONDS[-1]
            sleep(delay)

        request = Request(url=target_url, data=payload, headers=headers, method="POST")
        status, parsed, network_exc = _post_once(request, timeout)
        if network_exc is not None:
            if attempt >= attempts:
                _raise_dead_letter(handoff, attempt, _network_detail(network_exc), header_token)
            continue

        if status is not None and _accepted(status, parsed):
            handoff["delivery"]["status"] = "delivered"
            handoff["delivery"]["delivered_at"] = datetime.now(timezone.utc).isoformat()
            return {
                "status_code": status,
                "target_url": target_url,
                "response": parsed,
            }

        if status is not None and _retryable(status, parsed):
            if attempt >= attempts:
                _raise_dead_letter(handoff, attempt, f"HTTP {status}", header_token)
            continue

        _raise_rejected(handoff, status, header_token)

    raise HandoffDeliveryError(_scrub("handoff delivery failed", header_token)) from None
