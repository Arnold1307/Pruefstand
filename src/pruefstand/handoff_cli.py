"""Wrap a validated report in the versioned agent-handoff contract and optionally dispatch to ACTOR."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

from . import handoff as handoff_mod
from .events import emit_review_completed, emit_review_failed, emit_review_started, flush_spool
from .handoff import HandoffDeliveryError, create_handoff, deliver_handoff
from .report import ReportError
from .telemetry import cli_span, propagate_trace_on_requests


def _dead_letter_path(output: Path) -> Path:
    return output.with_name(output.name + ".dead-letter.json")


def _failure_code(exc: Exception) -> str:
    if isinstance(exc, HandoffDeliveryError):
        return "HANDOFF_DELIVERY_FAILED"
    if isinstance(exc, (json.JSONDecodeError, ReportError)):
        return "REPORT_INVALID"
    if isinstance(exc, (OSError, UnicodeError)):
        return "IO_ERROR"
    if isinstance(exc, ValueError):
        return "VALIDATION_ERROR"
    return "UNEXPECTED_ERROR"


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare a human-review-required agent handoff JSON artifact.")
    parser.add_argument("report", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--merge-request-iid")
    parser.add_argument("--task-id")
    parser.add_argument(
        "--merge-commit",
        help="Merge commit SHA from CI: 7 to 64 lowercase hex characters. Omit if unknown.",
    )
    parser.add_argument("--deliver-url", help="HTTP URL to POST agent-handoff.json to (e.g. ACTOR endpoint)")
    parser.add_argument("--actor-url", help="Alias for --deliver-url")
    parser.add_argument("--expected-head-sha", help="Reject delivery when this SHA differs from source.commit_sha")
    parser.add_argument("--max-attempts", type=int, default=3, help="Total delivery attempts (minimum 1)")
    args = parser.parse_args()

    handoff = None
    run_id = str(uuid.uuid4())
    with cli_span("pruefstand-handoff"):
        pending_spool = flush_spool(environ=os.environ)
        if pending_spool:
            print(f"pruefstand-handoff: {pending_spool} spooled event(s) still pending", file=sys.stderr)
        emit_review_started(run_id, environ=os.environ)
        try:
            report_data = json.loads(args.report.read_text(encoding="utf-8"))
            handoff = create_handoff(
                report_data=report_data,
                merge_request_iid=args.merge_request_iid,
                task_id=args.task_id,
                merge_commit=args.merge_commit,
            )

            deliver_url = args.deliver_url or args.actor_url or os.environ.get("PRUEFSTAND_ACTOR_URL")
            if deliver_url:
                with propagate_trace_on_requests(handoff_mod):
                    deliver_handoff(
                        handoff,
                        deliver_url,
                        expected_head_sha=args.expected_head_sha,
                        max_attempts=args.max_attempts,
                        token=os.environ.get("PRUEFSTAND_ACTOR_TOKEN"),
                    )

            args.output.write_text(json.dumps(handoff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            completed = emit_review_completed(
                handoff["report"],
                environ=os.environ,
                run_id=run_id,
                task_ref=handoff["source"].get("task_id"),
                merge_commit=handoff["source"].get("merge_commit"),
            )
            if completed.configured and completed.status != "sent":
                print(
                    "pruefstand-handoff: review.completed not delivered after retries; "
                    f"stored for the next run ({completed.path})",
                    file=sys.stderr,
                )
                return 2
        except (OSError, UnicodeError, json.JSONDecodeError, ReportError, ValueError, HandoffDeliveryError) as exc:
            emit_review_failed(run_id, _failure_code(exc), environ=os.environ)
            if (
                isinstance(exc, HandoffDeliveryError)
                and isinstance(handoff, dict)
                and handoff.get("delivery", {}).get("status") == "dead_letter"
            ):
                try:
                    dead_path = _dead_letter_path(args.output)
                    dead_path.write_text(json.dumps(handoff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    exc.dead_letter_path = str(dead_path)
                except OSError:
                    print("pruefstand-handoff: failed to write dead-letter artifact", file=sys.stderr)
            print(f"pruefstand-handoff: {exc}", file=sys.stderr)
            return 2
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
