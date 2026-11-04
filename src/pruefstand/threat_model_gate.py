"""Local feature threat-model structure gate. Offline, with no CVE lookup.

Changed paths come from repeated --changed-file arguments or from
--changed-file-list, one repo-relative path per line. This module does not
call git.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


_SENSITIVE_PREFIXES = (
    "web/",
    "src/pruefstand/feedback.py",
    "schema/review-feedback.schema.json",
)
_HEADINGS = ("Data flows", "Abuse cases", "Security verification")
_HEADING_LINE = re.compile(r"^#{1,6}\s+(.+?)\s*#*$")
_SEPARATOR_CELL = re.compile(r":?-{3,}:?")


def evaluate(changed_paths: list[str], model_text: str | None) -> list[dict]:
    """Return findings when a sensitive path changed.

    A change set with no sensitive path yields nothing. A sensitive change
    and a missing or blank model yield one CRITICAL finding. Heading gaps
    are CRITICAL. Empty or unassigned owner cells are HIGH.
    """
    sensitive = [_normalize(path) for path in changed_paths if _is_sensitive(path)]
    if not sensitive:
        return []
    if _blank(model_text):
        return [_finding("CRITICAL", sensitive[0], "missing threat model")]
    return _structure_findings(model_text, "threat-model")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a local feature threat model for required structure.")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--changed-file", action="append", dest="changed_files")
    parser.add_argument("--changed-file-list", type=Path, dest="changed_file_list")
    args = parser.parse_args(argv)
    try:
        model_text = args.model.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        print("unreadable model", file=sys.stderr)
        return 2
    try:
        changed = _load_changed_paths(args.changed_files, args.changed_file_list)
    except (OSError, UnicodeError):
        print("unreadable changed-file list", file=sys.stderr)
        return 2
    model_path = _normalize(args.model)
    if changed is None:
        findings = _structure_findings(model_text, model_path)
    else:
        findings = evaluate(changed, model_text)
        for finding in findings:
            if finding["message"] != "missing threat model":
                finding["path"] = model_path
    for finding in findings:
        print(json.dumps(finding, ensure_ascii=False))
    if any(item["severity"] == "CRITICAL" for item in findings):
        return 1
    return 0


def _load_changed_paths(changed_files: list[str] | None, list_path: Path | None) -> list[str] | None:
    """Return changed paths, or None when none were supplied.

    No flags, or a list that contains only blank lines and # comments, stays
    a structure-only check. Reading the list raises OSError or UnicodeError.
    """
    if changed_files is None and list_path is None:
        return None
    paths = list(changed_files or [])
    if list_path is not None:
        paths.extend(_read_changed_file_list(list_path))
    if not paths:
        return None
    return paths


def _read_changed_file_list(path: Path) -> list[str]:
    """Read one repo-relative path per line. Blank lines and # comments are ignored."""
    text = path.read_text(encoding="utf-8")
    paths = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        paths.append(_normalize(stripped))
    return paths


def _structure_findings(model_text: str | None, path: str) -> list[dict]:
    """Check headings and owner cells. A blank model is not a missing-model finding."""
    if _blank(model_text):
        return []
    assert model_text is not None
    findings = []
    for heading in _HEADINGS:
        if not _has_heading(model_text, heading):
            findings.append(_finding("CRITICAL", path, f'missing heading "{heading}"'))
    findings.extend(_owner_findings(model_text, path))
    return findings


def _normalize(path: str | Path) -> str:
    text = str(path).replace("\\", "/").strip()
    while text.startswith("./"):
        text = text[2:]
    return text


def _is_sensitive(path: str | Path) -> bool:
    normalized = _normalize(path)
    for prefix in _SENSITIVE_PREFIXES:
        if normalized == prefix or (prefix.endswith("/") and normalized.startswith(prefix)):
            return True
    return False


def _blank(model_text: str | None) -> bool:
    return model_text is None or not model_text.strip()


def _has_heading(model_text: str, required: str) -> bool:
    for line in _lines_outside_fences(model_text):
        match = _HEADING_LINE.match(line.strip())
        if match is None:
            continue
        heading = match.group(1).strip()
        if heading == required or heading.startswith(required + " "):
            return True
    return False


def _owner_findings(model_text: str, path: str) -> list[dict]:
    findings = []
    lines = _lines_outside_fences(model_text)
    index = 0
    while index < len(lines):
        header = _cells(lines[index])
        separator = _cells(lines[index + 1]) if index + 1 < len(lines) else None
        if header is None or separator is None or not _is_separator(separator):
            index += 1
            continue
        owner_at = _owner_index(header)
        index += 2
        while index < len(lines):
            row = _cells(lines[index])
            if row is None or _is_separator(row):
                break
            if owner_at is not None:
                owner = row[owner_at] if owner_at < len(row) else ""
                message = _owner_message(owner)
                if message is not None:
                    findings.append(_finding("HIGH", path, message))
            index += 1
    return findings


def _owner_index(header: list[str]) -> int | None:
    for index, cell in enumerate(header):
        if "owner" in cell.casefold():
            return index
    return None


def _owner_message(owner: str) -> str | None:
    if "unassigned" in owner.casefold():
        return "owner is unassigned"
    if not owner.strip():
        return "owner is empty"
    return None


def _cells(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return None
    return [cell.strip() for cell in stripped.strip("|").split("|")]


def _is_separator(cells: list[str]) -> bool:
    return bool(cells) and all(_SEPARATOR_CELL.fullmatch(cell) for cell in cells)


def _lines_outside_fences(model_text: str) -> list[str]:
    lines = []
    fenced = False
    for line in model_text.splitlines():
        if line.strip().startswith("```"):
            fenced = not fenced
            continue
        if not fenced:
            lines.append(line)
    return lines


def _finding(severity: str, path: str, message: str) -> dict:
    return {"severity": severity, "path": path, "message": message}


if __name__ == "__main__":
    raise SystemExit(main())
