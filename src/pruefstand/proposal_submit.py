"""Submit drafted rule proposals from pruefstand-rule-proposals to company-mcp.

Explicit, opt-in network delivery separated from ``pruefstand-rule-proposals`` so
drafting remains strictly offline and human approval is preserved on every proposal.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_SOURCE_SYSTEM = "pruefstand"
RULE_PROPOSALS_PATH = "/api/v1/rule-proposals"


class ProposalSubmitError(ValueError):
    """Raised when a proposal document or delivery configuration is invalid."""


def load_and_validate_proposals_doc(path: Path) -> dict[str, Any]:
    """Load and validate a schema-v1 proposal artifact written by ``pruefstand-rule-proposals``."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProposalSubmitError(f"cannot read proposals file {path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ProposalSubmitError("proposals document must be a JSON object")
    if raw.get("schema_version") != 1:
        raise ProposalSubmitError(f"unsupported schema_version: {raw.get('schema_version')!r} (expected 1)")
    proposals = raw.get("proposals")
    if not isinstance(proposals, list):
        raise ProposalSubmitError("proposals must be a JSON array")

    for index, item in enumerate(proposals):
        if not isinstance(item, dict):
            raise ProposalSubmitError(f"proposals[{index}] must be an object")
        rule_id = item.get("rule_id")
        if not isinstance(rule_id, str) or not rule_id.strip():
            raise ProposalSubmitError(f"proposals[{index}].rule_id must be a non-empty string")
        if item.get("status") != "draft":
            raise ProposalSubmitError(
                f"proposals[{index}].status must be 'draft' (got {item.get('status')!r}); auto-publishing is forbidden"
            )
        if item.get("requires_human_approval") is not True:
            raise ProposalSubmitError(f"proposals[{index}].requires_human_approval must be true")
    return raw


def resolve_endpoint(url: str) -> str:
    """Normalize a company-mcp base URL or explicit rule-proposals endpoint URL."""
    cleaned = (url or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ProposalSubmitError(f"company-mcp URL must be http(s): {url!r}")
    if parsed.path.endswith("/rule-proposals"):
        return cleaned
    return cleaned + RULE_PROPOSALS_PATH


def submit_proposals(
    document: dict[str, Any],
    *,
    url: str,
    token: str,
    tenant_id: str | None = None,
    source_system: str = DEFAULT_SOURCE_SYSTEM,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    """POST validated draft proposals to company-mcp ``POST /api/v1/rule-proposals``."""
    proposals = document.get("proposals", [])
    if not proposals:
        return []

    endpoint = resolve_endpoint(url)
    clean_token = (token or "").strip()
    if not clean_token:
        raise ProposalSubmitError("service token is required (COMPANY_MCP_SERVICE_TOKEN or --token)")

    payload = {
        "schema_version": document.get("schema_version", 1),
        "sourceSystem": (source_system or DEFAULT_SOURCE_SYSTEM).strip() or DEFAULT_SOURCE_SYSTEM,
        "proposals": proposals,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Company-Mcp-Token": clean_token,
    }
    if tenant_id and tenant_id.strip():
        headers["X-Tenant-Id"] = tenant_id.strip()

    if urllib.parse.urlparse(endpoint).scheme not in ("http", "https"):
        raise ProposalSubmitError(f"company-mcp URL must be http(s): {endpoint!r}")
    req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    try:
        # Reason: the scheme is checked above and the endpoint comes from resolve_endpoint.
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
            raw_resp = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace").strip()
        finally:
            exc.close()
        raise ProposalSubmitError(f"company-mcp rejected rule proposals with HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ProposalSubmitError(f"failed to reach company-mcp at {endpoint}: {exc}") from exc

    try:
        parsed = json.loads(raw_resp) if raw_resp.strip() else []
    except json.JSONDecodeError as exc:
        raise ProposalSubmitError(f"company-mcp returned invalid JSON: {exc}") from exc
    if not isinstance(parsed, list):
        raise ProposalSubmitError("company-mcp response must be a JSON array")
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Submit drafted rule proposals to company-mcp (/api/v1/rule-proposals)."
    )
    parser.add_argument("proposals_file", type=Path, help="JSON file produced by pruefstand-rule-proposals")
    parser.add_argument(
        "--url",
        default=os.environ.get("COMPANY_MCP_RULE_PROPOSALS_URL") or os.environ.get("COMPANY_MCP_URL", ""),
        help="company-mcp base URL or full /api/v1/rule-proposals URL",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("COMPANY_MCP_SERVICE_TOKEN", ""),
        help="Service token sent in X-Company-Mcp-Token",
    )
    parser.add_argument(
        "--tenant-id",
        default=os.environ.get("COMPANY_MCP_TENANT_ID", ""),
        help="Optional tenant UUID sent in X-Tenant-Id",
    )
    parser.add_argument("--source-system", default=DEFAULT_SOURCE_SYSTEM)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--dry-run", action="store_true", help="Validate only; do not send HTTP requests")
    args = parser.parse_args(argv)

    try:
        doc = load_and_validate_proposals_doc(args.proposals_file)
        if args.dry_run:
            summary = {
                "dry_run": True,
                "proposal_count": len(doc["proposals"]),
                "rule_ids": [p["rule_id"] for p in doc["proposals"]],
            }
            print(json.dumps(summary, ensure_ascii=False))
            return 0
        if not doc["proposals"]:
            print(json.dumps({"submitted": 0, "ids": []}, ensure_ascii=False))
            return 0
        created = submit_proposals(
            doc,
            url=args.url,
            token=args.token,
            tenant_id=args.tenant_id or None,
            source_system=args.source_system,
            timeout=args.timeout,
        )
        print(json.dumps({"submitted": len(created), "ids": [c.get("id") for c in created]}, ensure_ascii=False))
        return 0
    except ProposalSubmitError as exc:
        print(f"pruefstand-submit-proposals: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
