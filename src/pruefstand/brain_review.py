"""Fail-closed client and CLI for company-brain merge request reviews.

Posts merge request metadata and a unified diff to ``POST /api/reviews/merge-request``
with ``X-Company-Brain-Token`` authentication. Never forwards tokens on redirects,
never sends diffs exceeding the size limit or containing secret indicators, and
converts rejections into Prüfstand schema-v2 findings.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from .diff_scan import contains_secret_indicators
from .report import MAX_FINDINGS, MAX_TEXT, validate_report
from .telemetry import cli_span, current_traceparent, parse_traceparent

MAX_DIFF_CHARS = 200_000
MAX_HTTP_BYTES = 5_000_000
DEFAULT_TIMEOUT_SECONDS = 30.0
_REVIEW_PATH = "/api/reviews/merge-request"
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
_TRUTHY = {"1", "true", "yes"}
_GITLAB_PAT_RE = re.compile(r"\bglpat-[A-Za-z0-9_-]{16,255}\b")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}")


class BrainReviewError(RuntimeError):
    """Raised when company-brain configuration is invalid or incomplete."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow HTTP redirects or forward X-Company-Brain-Token to another origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _redact(text: str, token: str = "") -> str:
    cleaned = text
    if token:
        cleaned = cleaned.replace(token, "[REDACTED]")
    cleaned = _GITLAB_PAT_RE.sub("[REDACTED]", cleaned)
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", cleaned)
    return cleaned


def contains_sensitive_material(text: str) -> bool:
    """Return True if *text* contains secret indicators or token shapes."""
    if not text:
        return False
    if contains_secret_indicators(text):
        return True
    return bool(_GITLAB_PAT_RE.search(text) or _BEARER_RE.search(text))


def build_review_endpoint(base_url: str, *, allow_insecure_http: bool = False) -> str:
    """Validate and resolve the ``/api/reviews/merge-request`` endpoint URL."""
    raw = base_url.strip()
    if not raw:
        raise BrainReviewError("company-brain URL must not be empty")
    parsed = urllib.parse.urlparse(raw)
    hostname = (parsed.hostname or "").rstrip(".").lower()
    if not hostname or parsed.username is not None or parsed.password is not None:
        raise BrainReviewError("company-brain URL contains invalid authority or credentials")
    if parsed.query or parsed.fragment:
        raise BrainReviewError("company-brain URL must not contain query parameters or fragments")

    try:
        ip = ipaddress.ip_address(hostname)
        if ip.is_link_local:
            raise BrainReviewError("company-brain URL must not target link-local addresses")
    except ValueError:
        pass

    is_loopback = hostname in _LOOPBACK_HOSTS
    if parsed.scheme == "https":
        pass
    elif parsed.scheme == "http" and (is_loopback or allow_insecure_http):
        pass
    else:
        raise BrainReviewError(
            "company-brain URL must use HTTPS (HTTP is allowed only for loopback or explicit allow_insecure_http)"
        )

    base = raw.rstrip("/")
    if base.endswith(_REVIEW_PATH):
        return base
    return f"{base}{_REVIEW_PATH}"


@dataclass(frozen=True)
class BrainReviewConfig:
    """Validated runtime settings for calling company-brain."""

    base_url: str
    token: str
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    allow_insecure_http: bool = False

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        token_env: str = "COMPANY_BRAIN_TOKEN",
        base_url: str | None = None,
        allow_insecure_http: bool | None = None,
    ) -> "BrainReviewConfig | None":
        source = os.environ if env is None else env
        url_val = (base_url if base_url is not None else source.get("COMPANY_BRAIN_URL", "")).strip()
        token_val = source.get(token_env, "").strip()
        if not url_val and not token_val:
            return None
        if not url_val or not token_val:
            raise BrainReviewError(
                f"Both COMPANY_BRAIN_URL and {token_env} must be configured when company-brain review is enabled"
            )

        timeout_raw = source.get("COMPANY_BRAIN_TIMEOUT_SECONDS", "").strip()
        timeout_val = DEFAULT_TIMEOUT_SECONDS
        if timeout_raw:
            try:
                timeout_val = float(timeout_raw)
            except ValueError as exc:
                raise BrainReviewError("COMPANY_BRAIN_TIMEOUT_SECONDS must be a positive number") from exc
            if timeout_val <= 0:
                raise BrainReviewError("COMPANY_BRAIN_TIMEOUT_SECONDS must be positive")

        insecure_flag = (
            allow_insecure_http
            if allow_insecure_http is not None
            else source.get("COMPANY_BRAIN_ALLOW_INSECURE_HTTP", "").strip().lower() in _TRUTHY
        )
        endpoint = build_review_endpoint(url_val, allow_insecure_http=insecure_flag)
        return cls(
            base_url=endpoint,
            token=token_val,
            timeout_seconds=timeout_val,
            allow_insecure_http=insecure_flag,
        )


def _fail_closed(code: str, summary: str, *, spec_path: str = "", quote: str = "") -> dict[str, Any]:
    return {
        "ok": False,
        "reasons": [
            {
                "code": code,
                "summary": summary,
                "specPath": spec_path,
                "quote": quote,
            }
        ],
        "checkedSpecs": [],
    }


def _normalize_response(payload: Any, *, fallback_code: str = "BRAIN_UNAVAILABLE") -> dict[str, Any]:
    if not isinstance(payload, dict):
        return _fail_closed(fallback_code, "company-brain returned an invalid JSON payload.")

    if "ok" in payload and isinstance(payload["ok"], bool):
        raw_reasons = payload.get("reasons")
        reasons: list[dict[str, str]] = []
        if isinstance(raw_reasons, list):
            for entry in raw_reasons:
                if not isinstance(entry, dict):
                    continue
                reasons.append(
                    {
                        "code": str(entry.get("code") or fallback_code),
                        "summary": str(entry.get("summary") or "Merge-Request-Prüfung ohne Details blockiert."),
                        "specPath": str(entry.get("specPath") or ""),
                        "quote": str(entry.get("quote") or ""),
                    }
                )
        raw_specs = payload.get("checkedSpecs")
        checked_specs = [str(item) for item in raw_specs] if isinstance(raw_specs, list) else []
        ok_flag = bool(payload["ok"])
        if not ok_flag and not reasons:
            reasons.append(
                {
                    "code": fallback_code,
                    "summary": "company-brain hat den Merge Request ohne spezifische Begründung abgelehnt.",
                    "specPath": "",
                    "quote": "",
                }
            )
        return {
            "ok": ok_flag,
            "reasons": reasons,
            "checkedSpecs": checked_specs,
        }

    # Spring ProblemDetail or similar structured error payload
    if isinstance(payload.get("code"), str) or isinstance(payload.get("detail"), str):
        code = str(payload.get("code") or fallback_code)
        detail = str(payload.get("detail") or payload.get("title") or "company-brain request failed.")
        return _fail_closed(code, detail)

    return _fail_closed(fallback_code, "company-brain response missed expected 'ok' decision.")


def review_merge_request(
    config: BrainReviewConfig,
    *,
    project: str,
    diff: str,
    merge_request_iid: int | None = None,
    title: str = "",
    source_branch: str = "",
    target_branch: str = "",
    spec_refs: Sequence[str] = (),
    traceparent: str | None = None,
) -> dict[str, Any]:
    """Call ``POST /api/reviews/merge-request`` and fail closed on invalid input, secrets, or errors."""
    if not isinstance(diff, str) or not diff.strip():
        return _fail_closed("DIFF_REQUIRED", "Der Merge-Request-Diff ist leer.")
    if len(diff) > MAX_DIFF_CHARS:
        return _fail_closed(
            "DIFF_TOO_LARGE",
            f"Der Diff überschreitet das Limit von {MAX_DIFF_CHARS} Zeichen ({len(diff)}).",
        )

    cleaned_project = project.strip()
    cleaned_title = title.strip()
    cleaned_refs = [str(ref).strip() for ref in spec_refs if str(ref).strip()]
    if (
        contains_sensitive_material(diff)
        or contains_sensitive_material(cleaned_title)
        or any(contains_sensitive_material(ref) for ref in cleaned_refs)
    ):
        return _fail_closed(
            "SECRET",
            "Lokaler Secret-Check hat sensible Zugangsdaten erkannt; Diff wurde nicht an company-brain gesendet.",
        )

    endpoint = build_review_endpoint(config.base_url, allow_insecure_http=config.allow_insecure_http)
    payload: dict[str, Any] = {
        "project": cleaned_project,
        "mergeRequestIid": merge_request_iid,
        "title": cleaned_title,
        "sourceBranch": source_branch.strip(),
        "targetBranch": target_branch.strip(),
        "specRefs": cleaned_refs,
        "diff": diff,
    }
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Company-Brain-Token": config.token,
    }
    tp = traceparent or current_traceparent()
    if tp and parse_traceparent(tp):
        headers["traceparent"] = tp.strip()

    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(endpoint, data=body_bytes, headers=headers, method="POST")
    if endpoint.startswith("http://"):
        opener = urllib.request.OpenerDirector()
        for handler in (
            urllib.request.UnknownHandler(),
            urllib.request.HTTPHandler(),
            urllib.request.HTTPDefaultErrorHandler(),
            _NoRedirect(),
            urllib.request.HTTPErrorProcessor(),
        ):
            opener.add_handler(handler)
    else:
        opener = urllib.request.build_opener(_NoRedirect())

    try:
        with opener.open(request, timeout=config.timeout_seconds) as response:
            raw = response.read(MAX_HTTP_BYTES + 1)
            if len(raw) > MAX_HTTP_BYTES:
                return _fail_closed("BRAIN_UNAVAILABLE", "Antwort von company-brain überschreitet das Größenlimit.")
            parsed = json.loads(raw.decode("utf-8"))
            return _normalize_response(parsed)
    except urllib.error.HTTPError as exc:
        status_code = exc.code
        raw = b""
        try:
            raw = exc.read(MAX_HTTP_BYTES + 1)
        except OSError:
            raw = b""
        finally:
            exc.close()
        if raw and len(raw) <= MAX_HTTP_BYTES:
            try:
                parsed = json.loads(raw.decode("utf-8"))
                normalized = _normalize_response(parsed, fallback_code=f"HTTP_{status_code}")
                normalized["ok"] = False
                return normalized
            except (UnicodeError, json.JSONDecodeError):
                pass
        return _fail_closed(
            f"HTTP_{status_code}",
            f"company-brain antwortete mit HTTP {status_code} (ohne strukturierte Details).",
        )
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        detail = _redact(f"{type(exc).__name__}: {exc}", config.token)
        return _fail_closed("BRAIN_UNAVAILABLE", f"company-brain nicht erreichbar ({detail}).")


def _clip(text: str, limit: int = MAX_TEXT) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def brain_reasons_to_findings(
    result: Mapping[str, Any],
    *,
    default_file: str = "MERGE_REQUEST",
) -> list[dict[str, Any]]:
    """Convert failed company-brain review reasons into Prüfstand schema-v2 findings."""
    if result.get("ok") is True:
        return []

    raw_reasons = result.get("reasons")
    reasons: list[Mapping[str, Any]] = (
        [r for r in raw_reasons if isinstance(r, Mapping)] if isinstance(raw_reasons, list) else []
    )
    if not reasons:
        reasons = [{"code": "REVIEW_BLOCKED", "summary": "company-brain Review blockiert.", "specPath": "", "quote": ""}]

    findings: list[dict[str, Any]] = []
    for idx, reason in enumerate(reasons[:MAX_FINDINGS]):
        code = str(reason.get("code") or "REVIEW_BLOCKED").strip() or "REVIEW_BLOCKED"
        summary = str(reason.get("summary") or f"company-brain Blockade ({code})").strip()
        spec_path = str(reason.get("specPath") or "").strip()
        quote = str(reason.get("quote") or "").strip()

        category = "security" if code == "SECRET" else "functional"
        if code == "SECRET":
            severity = "critical"
            confidence = 1.0
        elif code in {"SPEC_CONFLICT", "UNAUTHENTICATED", "DIFF_REQUIRED", "DIFF_TOO_LARGE"}:
            severity = "high"
            confidence = 0.95 if code in {"SPEC_CONFLICT", "DIFF_REQUIRED", "DIFF_TOO_LARGE"} else 0.9
        else:
            severity = "medium"
            confidence = 0.7

        target_file = spec_path or default_file
        evidence_parts = [f"Code: {code}"]
        if spec_path:
            evidence_parts.append(f"Spec: {spec_path}")
        if quote:
            evidence_parts.append(f"Zitat: {quote}")

        digest = hashlib.sha256(f"{idx}:{code}:{target_file}:{summary}".encode("utf-8")).hexdigest()[:10]
        findings.append(
            {
                "id": f"CB-{code}-{digest}",
                "rule_id": _clip(f"COMPANY-BRAIN-{code}"),
                "file": _clip(target_file),
                "line": None,
                "category": category,
                "severity": severity,
                "confidence": confidence,
                "title": _clip(f"company-brain {code}: {summary}", 200),
                "explanation": _clip(summary),
                "evidence": _clip(" | ".join(evidence_parts)),
                "status": "open",
            }
        )
    return findings


def _valid_sha(raw: str | None) -> str:
    candidate = (raw or "").strip()
    if re.fullmatch(r"[0-9a-f]{7,64}", candidate, re.IGNORECASE):
        return candidate.lower()
    return "0" * 40


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point ``pruefstand-brain-review``."""
    parser = argparse.ArgumentParser(
        prog="pruefstand-brain-review",
        description="Validate a unified diff against company-brain specs (/api/reviews/merge-request).",
    )
    parser.add_argument("--diff-file", required=True, help="Unified diff path, or '-' for stdin")
    parser.add_argument("--project", default=None, help="GitLab project path (or GITHUB_REPOSITORY / CI_PROJECT_PATH)")
    parser.add_argument("--mr-iid", type=int, default=None, help="Optional MR/PR number")
    parser.add_argument("--title", default="", help="Optional MR/PR title")
    parser.add_argument("--source-branch", default="", help="Optional source branch")
    parser.add_argument("--target-branch", default="", help="Optional target branch")
    parser.add_argument("--spec-ref", action="append", default=[], help="Spec reference (repeatable)")
    parser.add_argument("--brain-url", default=None, help="company-brain base URL (default: COMPANY_BRAIN_URL)")
    parser.add_argument(
        "--brain-token-env",
        default="COMPANY_BRAIN_TOKEN",
        help="Environment variable holding X-Company-Brain-Token (default: COMPANY_BRAIN_TOKEN)",
    )
    parser.add_argument(
        "--allow-insecure-http",
        action="store_true",
        default=None,
        help="Allow non-loopback plain HTTP (not recommended outside isolated dev networks)",
    )
    parser.add_argument("--commit-sha", default=None, help="Commit SHA for optional schema-v2 report output")
    parser.add_argument("--output", type=Path, default=None, help="Write raw company-brain decision JSON")
    parser.add_argument("--findings-output", type=Path, default=None, help="Write schema-v2 findings report JSON")

    args = parser.parse_args(list(argv) if argv is not None else None)

    project = (
        args.project
        or os.getenv("PRUEFSTAND_GITLAB_PROJECT")
        or os.getenv("CI_PROJECT_PATH")
        or os.getenv("GITHUB_REPOSITORY")
        or ""
    ).strip()
    if not project:
        print("pruefstand-brain-review: --project or repository env var is required", file=sys.stderr)
        return 3

    try:
        if args.diff_file == "-":
            diff_text = sys.stdin.read()
        else:
            diff_text = Path(args.diff_file).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"pruefstand-brain-review: could not read diff ({exc})", file=sys.stderr)
        return 3

    try:
        config = BrainReviewConfig.from_env(
            token_env=args.brain_token_env,
            base_url=args.brain_url,
            allow_insecure_http=args.allow_insecure_http,
        )
        if config is None:
            raise BrainReviewError(f"COMPANY_BRAIN_URL and {args.brain_token_env} must be configured")
    except BrainReviewError as exc:
        print(f"pruefstand-brain-review: {exc}", file=sys.stderr)
        return 3

    with cli_span("pruefstand-brain-review"):
        result = review_merge_request(
            config,
            project=project,
            diff=diff_text,
            merge_request_iid=args.mr_iid,
            title=args.title,
            source_branch=args.source_branch,
            target_branch=args.target_branch,
            spec_refs=args.spec_ref,
        )

    if args.output is not None:
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.findings_output is not None:
        sha = _valid_sha(args.commit_sha or os.getenv("CI_COMMIT_SHA") or os.getenv("GITHUB_SHA"))
        report = validate_report(
            {
                "schema_version": 2,
                "project": project,
                "commit_sha": sha,
                "rule_version": "company-brain-1",
                "findings": brain_reasons_to_findings(result),
            }
        )
        args.findings_output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") is True else 2


if __name__ == "__main__":
    raise SystemExit(main())
