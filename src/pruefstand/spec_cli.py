"""``pruefstand-spec check <file>`` – validate a factory-spec/v1 file before a review uses it."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .spec import SpecError, load_spec, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pruefstand-spec", description="Validate factory-spec/v1 files.")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate one spec file and print a summary")
    check.add_argument("spec", type=Path)
    args = parser.parse_args(argv)
    try:
        spec = load_spec(args.spec)
    except SpecError as exc:
        print(f"pruefstand-spec: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary(spec), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
