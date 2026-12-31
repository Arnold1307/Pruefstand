"""Validate a local review-feedback artifact and print its normalized JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .feedback import FeedbackError, validate_feedback


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Pruefstand human review-feedback JSON artifact.")
    parser.add_argument("feedback", type=Path, help="feedback JSON input path")
    args = parser.parse_args()
    try:
        value = json.loads(args.feedback.read_text(encoding="utf-8"))
        normalized = validate_feedback(value)
    except (OSError, UnicodeError, json.JSONDecodeError, FeedbackError) as exc:
        print(f"pruefstand-feedback: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(normalized, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
