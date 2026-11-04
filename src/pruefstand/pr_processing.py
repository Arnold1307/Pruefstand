"""Diff parsing and PR compression, modelled on PR-Agent's pr_processing.

Unified diffs are split into per-file patches, rendered with new-file line
numbers (``__new hunk__`` / ``__old hunk__``) so a model can cite exact lines,
and compressed into a character budget: largest relevant changes first,
remaining files are listed by name only.
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field

_HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$")
MAX_DIFF_CHARS = 5_000_000
MAX_DIFF_LINES = 250_000


@dataclass
class HunkLine:
    marker: str  # "+", "-" or " "
    text: str
    new_line: int | None


@dataclass
class Hunk:
    header: str
    lines: list[HunkLine] = field(default_factory=list)


@dataclass
class FilePatch:
    path: str
    old_path: str
    hunks: list[Hunk] = field(default_factory=list)
    is_binary: bool = False
    is_deleted: bool = False
    is_new: bool = False

    @property
    def added(self) -> int:
        return sum(1 for h in self.hunks for line in h.lines if line.marker == "+")

    @property
    def removed(self) -> int:
        return sum(1 for h in self.hunks for line in h.lines if line.marker == "-")

    def added_lines(self) -> set[int]:
        return {line.new_line for h in self.hunks for line in h.lines
                if line.marker == "+" and line.new_line is not None}


def _strip_prefix(value: str) -> str:
    value = value.strip()
    if value.startswith(("a/", "b/")):
        return value[2:]
    return value


def parse_unified_diff(diff: str) -> list[FilePatch]:
    """Parse a git-style unified diff. Limits match the scanner's input caps."""
    if not isinstance(diff, str):
        raise TypeError("diff must be text")
    if len(diff) > MAX_DIFF_CHARS:
        raise ValueError(f"diff exceeds {MAX_DIFF_CHARS} characters")
    lines = diff.splitlines()
    if len(lines) > MAX_DIFF_LINES:
        raise ValueError(f"diff exceeds {MAX_DIFF_LINES} lines")
    files: list[FilePatch] = []
    current: FilePatch | None = None
    hunk: Hunk | None = None
    new_line = 0
    for raw in lines:
        if raw.startswith("diff --git "):
            parts = raw[len("diff --git "):].split(" b/", 1)
            old = _strip_prefix(parts[0])
            new = parts[1] if len(parts) == 2 else old
            current = FilePatch(path=new, old_path=old)
            files.append(current)
            hunk = None
            continue
        if current is None:
            if raw.startswith("--- "):
                current = FilePatch(path="unknown", old_path=_strip_prefix(raw[4:]))
                files.append(current)
            else:
                continue
        match = _HUNK.match(raw)
        if match:
            new_line = int(match.group(2))
            hunk = Hunk(header=raw)
            current.hunks.append(hunk)
            continue
        if hunk is None:
            if raw.startswith("Binary files ") or raw.startswith("GIT binary patch"):
                current.is_binary = True
            elif raw.startswith("deleted file mode"):
                current.is_deleted = True
            elif raw.startswith("new file mode"):
                current.is_new = True
            elif raw.startswith("--- "):
                if raw[4:].strip() == "/dev/null":
                    current.is_new = True
                else:
                    current.old_path = _strip_prefix(raw[4:])
            elif raw.startswith("+++ "):
                target = raw[4:].strip()
                if target == "/dev/null":
                    current.is_deleted = True
                else:
                    current.path = _strip_prefix(target)
            continue
        if raw.startswith("\\"):
            continue
        marker = raw[:1] or " "
        if marker == "+":
            hunk.lines.append(HunkLine("+", raw[1:], new_line))
            new_line += 1
        elif marker == "-":
            hunk.lines.append(HunkLine("-", raw[1:], None))
        elif marker == " ":
            hunk.lines.append(HunkLine(" ", raw[1:], new_line))
            new_line += 1
        else:
            # A new header without "diff --git" (plain unified diff) ends the hunk.
            hunk = None
    return files


def added_locations(diff: str) -> set[tuple[str, int]]:
    """All (path, new line) pairs of added lines; used to validate model citations."""
    return {(patch.path, line) for patch in parse_unified_diff(diff) for line in patch.added_lines()}


def format_patch_with_line_numbers(patch: FilePatch) -> str:
    """Render one file like PR-Agent: numbered new hunk, unnumbered old hunk."""
    out = [f"## Datei: '{patch.path}'"]
    if patch.old_path and patch.old_path != patch.path:
        out.append(f"(umbenannt von '{patch.old_path}')")
    for hunk in patch.hunks:
        match = _HUNK.match(hunk.header)
        section = match.group(3).strip() if match else ""
        out.append("")
        out.append(f"@@ {section}".rstrip())
        out.append("__new hunk__")
        for line in hunk.lines:
            if line.marker in {"+", " "}:
                out.append(f"{line.new_line} {line.marker}{line.text}")
        if any(line.marker == "-" for line in hunk.lines):
            out.append("__old hunk__")
            for line in hunk.lines:
                if line.marker in {"-", " "}:
                    out.append(f"{line.marker}{line.text}")
    return "\n".join(out)


@dataclass
class CompressedDiff:
    text: str
    included: list[str]
    omitted: list[str]
    skipped: list[str]


def compress_diff(patches: list[FilePatch], *, max_chars: int,
                  ignore_globs: list[str] | tuple[str, ...] = (),
                  skip_deleted: bool = True) -> CompressedDiff:
    """Fit as many relevant file patches as possible into ``max_chars``.

    Files with the most added lines go first (PR-Agent sorts by token weight).
    Binary, ignored and deleted-only files are skipped; files that no longer
    fit are listed by name so reviewers know what the model did not see.
    """
    skipped: list[str] = []
    candidates: list[FilePatch] = []
    for patch in patches:
        name = patch.path.rsplit("/", 1)[-1]
        if patch.is_binary or any(fnmatch.fnmatch(patch.path, g) or fnmatch.fnmatch(name, g)
                                  for g in ignore_globs):
            skipped.append(patch.path)
        elif skip_deleted and (patch.is_deleted or (patch.removed and not patch.added)):
            skipped.append(patch.path)
        elif patch.hunks:
            candidates.append(patch)
    candidates.sort(key=lambda p: (-p.added, p.path))
    parts: list[str] = []
    included: list[str] = []
    omitted: list[str] = []
    used = 0
    for patch in candidates:
        rendered = format_patch_with_line_numbers(patch)
        cost = len(rendered) + 2
        if used + cost <= max_chars:
            parts.append(rendered)
            included.append(patch.path)
            used += cost
        else:
            omitted.append(patch.path)
    return CompressedDiff("\n\n".join(parts), included, omitted, skipped)


def estimate_effort(patches: list[FilePatch]) -> int:
    """Deterministic 1–5 review-effort estimate when no model is used."""
    changed = sum(p.added + p.removed for p in patches)
    files = len(patches)
    score = 1
    for threshold in (50, 200, 500, 1000):
        if changed > threshold:
            score += 1
    if files > 20:
        score = min(5, score + 1)
    return score
