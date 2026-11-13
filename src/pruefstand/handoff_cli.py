"""Wrap a validated report in the versioned agent-handoff contract and optionally dispatch to ACTOR."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import handoff as handoff_mod
from .events import emit_review_completed
from .handoff import HandoffDeliveryError, create_handoff, deliver_handoff
from .report import ReportError
from .telemetry import cli_span, propagate_trace_on_requests


def _dead_letter_path(output: Path) -> Path:
    return output.with_name(output.name + ".dead-letter.json")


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
    with cli_span("pruefstand-handoff"):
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
            emit_review_completed(
                handoff["report"],
                environ=os.environ,
                task_ref=handoff["source"].get("task_id"),
                merge_commit=handoff["source"].get("merge_commit"),
            )
        except (OSError, UnicodeError, json.JSONDecodeError, ReportError, ValueError, HandoffDeliveryError) as exc:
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
