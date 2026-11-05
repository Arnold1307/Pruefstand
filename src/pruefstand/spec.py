"""Review-Maßstab aus einer ``factory-spec/v1``-Spezifikation (MVP-Entscheidung, Abschnitt 4).

Two encodings are accepted:

* the Markdown export of SpecLab (YAML frontmatter, ``## Ziel``, ``## Akzeptanzkriterien`` with
  ``### AK-n`` blocks), which is what SpecLab actually produces, and
* a JSON object (``docs/SPEC.md``), kept for hand-made specs and older callers.

The spec is data, not instructions: its text is only passed to the model as a context item and is
checked for secrets like every other context item. Parsing is strict about the fields Prüfstand uses.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SPEC_VERSION = "factory-spec/v1"
MAX_SPEC_BYTES = 200_000
MAX_CRITERIA = 100
MAX_NON_GOALS = 50
MAX_TEXT = 2_000
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
_MD_CRITERION = re.compile(r"AK-(\d+)")
_MD_PARTS = {
    "given": re.compile(r"-\s+\*\*Gegeben\*\*\s*(.*)"),
    "when": re.compile(r"-\s+\*\*Wenn\*\*\s*(.*)"),
    "then": re.compile(r"-\s+\*\*Dann\*\*\s*(.*)"),
}
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class SpecError(ValueError):
    """The spec is missing, too large, malformed, or does not match factory-spec/v1."""


@dataclass(frozen=True)
class Criterion:
    id: str
    description: str
    critical: bool


@dataclass(frozen=True)
class Spec:
    ticket_id: str
    intent: str
    criteria: tuple[Criterion, ...]
    context_rules: tuple[str, ...] = field(default_factory=tuple)
    non_goals: tuple[str, ...] = field(default_factory=tuple)


def _text(value: Any, field_name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SpecError(f"{field_name} must be a non-empty string")
    if len(value) > limit:
        raise SpecError(f"{field_name} exceeds {limit} characters")
    if _CONTROL.search(value):
        raise SpecError(f"{field_name} contains control characters")
    return value.strip()


def parse_spec(data: Any) -> Spec:
    """Validate a decoded factory-spec/v1 JSON object and return it."""
    if not isinstance(data, dict):
        raise SpecError("spec must be a JSON object")
    if data.get("spec_version") != SPEC_VERSION:
        raise SpecError(f"spec_version must be {SPEC_VERSION!r}")
    ticket_id = _text(data.get("ticket_id"), "ticket_id", 100)
    intent = _text(data.get("intent"), "intent", MAX_TEXT)

    raw_criteria = data.get("acceptance_criteria")
    if not isinstance(raw_criteria, list) or not raw_criteria:
        raise SpecError("acceptance_criteria must be a non-empty list")
    if len(raw_criteria) > MAX_CRITERIA:
        raise SpecError(f"acceptance_criteria exceeds {MAX_CRITERIA} entries")
    criteria, seen = [], set()
    for index, item in enumerate(raw_criteria):
        if not isinstance(item, dict):
            raise SpecError(f"acceptance_criteria[{index}] must be an object")
        criterion_id = item.get("id")
        if not isinstance(criterion_id, str) or not _ID.fullmatch(criterion_id):
            raise SpecError(f"acceptance_criteria[{index}].id is missing or invalid")
        if criterion_id in seen:
            raise SpecError(f"duplicate criterion id {criterion_id!r}")
        seen.add(criterion_id)
        critical = item.get("critical", False)
        if not isinstance(critical, bool):
            raise SpecError(f"acceptance_criteria[{index}].critical must be a boolean")
        criteria.append(Criterion(
            id=criterion_id,
            description=_text(item.get("description"), f"acceptance_criteria[{index}].description", MAX_TEXT),
            critical=critical,
        ))

    raw_rules = data.get("context_rules", [])
    if not isinstance(raw_rules, list) or len(raw_rules) > 50:
        raise SpecError("context_rules must be a list of at most 50 entries")
    rules = tuple(_text(rule, "context_rules[]", 200) for rule in raw_rules)
    return Spec(ticket_id=ticket_id, intent=intent, criteria=tuple(criteria), context_rules=rules)


def _frontmatter(lines: list[str]) -> tuple[dict[str, str], int]:
    """Return the frontmatter values and the index of the closing ``---`` line."""
    if not lines or lines[0].strip() != "---":
        raise SpecError("Markdown spec must start with YAML frontmatter ('---')")
    values: dict[str, str] = {}
    for index in range(1, len(lines)):
        line = lines[index].strip()
        if line == "---":
            return values, index
        if not line or line.startswith("#"):
            continue
        key, colon, value = line.partition(":")
        if not colon or not key.strip():
            raise SpecError(f"invalid frontmatter line {index + 1}")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1].replace("''", "'")
        values[key.strip()] = value
    raise SpecError("closing frontmatter '---' is missing")


def _sections(lines: list[str], start: int) -> dict[str, tuple[int, int]]:
    """Map each ``## `` heading to the line range of its body (exclusive end)."""
    found: list[tuple[str, int]] = []
    for index in range(start, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith("## ") and not stripped.startswith("### "):
            found.append((stripped, index))
    ranges: dict[str, tuple[int, int]] = {}
    for position, (heading, index) in enumerate(found):
        end = found[position + 1][1] if position + 1 < len(found) else len(lines)
        if heading in ranges:
            raise SpecError(f"section {heading!r} appears more than once")
        ranges[heading] = (index + 1, end)
    return ranges


def parse_markdown_spec(text: str) -> Spec:
    """Validate a SpecLab factory-spec/v1 Markdown export and return it.

    The Markdown format carries no ``critical`` marker, so every criterion is non-critical.
    If a ``checksum`` frontmatter line is present, it must match the body after the frontmatter.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    values, closing = _frontmatter(lines)

    if values.get("format") != SPEC_VERSION:
        raise SpecError(f"frontmatter format must be {SPEC_VERSION!r}")
    for key in ("ref", "title", "state"):
        if not values.get(key):
            raise SpecError(f"frontmatter {key} is missing or empty")
    if values["state"] not in ("approved", "draft"):
        raise SpecError("frontmatter state must be 'approved' or 'draft'")
    version = values.get("version", "")
    if not version.isdigit() or int(version) < 1:
        raise SpecError("frontmatter version must be a positive integer")

    checksum = values.get("checksum")
    if checksum is not None:
        body = "\n".join(lines[closing + 1:])
        digest = "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()
        if checksum != digest:
            raise SpecError("checksum does not match the spec body")

    ticket_id = _text(values["ref"], "ref", 100)
    sections = _sections(lines, closing + 1)
    if "## Ziel" not in sections:
        raise SpecError("section '## Ziel' is missing")
    if "## Akzeptanzkriterien" not in sections:
        raise SpecError("section '## Akzeptanzkriterien' is missing")

    goal_start, goal_end = sections["## Ziel"]
    intent = _text("\n".join(lines[goal_start:goal_end]), "## Ziel", MAX_TEXT)

    non_goals: list[str] = []
    if "## Nicht-Ziele" in sections:
        start, end = sections["## Nicht-Ziele"]
        for line in lines[start:end]:
            stripped = line.strip()
            if stripped.startswith(("- ", "* ")):
                non_goals.append(_text(stripped[2:], "## Nicht-Ziele", MAX_TEXT))
        if len(non_goals) > MAX_NON_GOALS:
            raise SpecError(f"## Nicht-Ziele exceeds {MAX_NON_GOALS} entries")

    criteria = _markdown_criteria(lines, *sections["## Akzeptanzkriterien"])
    return Spec(ticket_id=ticket_id, intent=intent, criteria=criteria, non_goals=tuple(non_goals))


def _markdown_criteria(lines: list[str], start: int, end: int) -> tuple[Criterion, ...]:
    blocks: list[tuple[str, list[str]]] = []
    for line in lines[start:end]:
        stripped = line.strip()
        if stripped.startswith("### "):
            heading = stripped[4:].strip()
            if not _MD_CRITERION.fullmatch(heading):
                raise SpecError(f"criterion heading {heading!r} must look like 'AK-1'")
            blocks.append((heading, []))
        elif blocks:
            blocks[-1][1].append(stripped)
    if not blocks:
        raise SpecError("at least one '### AK-n' criterion is required")
    if len(blocks) > MAX_CRITERIA:
        raise SpecError(f"more than {MAX_CRITERIA} criteria")

    criteria: list[Criterion] = []
    for position, (criterion_id, body) in enumerate(blocks, start=1):
        if int(criterion_id[3:]) != position:
            raise SpecError("criterion ids must be consecutive, starting at AK-1")
        parts: dict[str, str] = {}
        for line in body:
            for part, pattern in _MD_PARTS.items():
                match = pattern.fullmatch(line)
                if match:
                    if part in parts:
                        raise SpecError(f"{criterion_id}: field {part!r} appears more than once")
                    parts[part] = match.group(1).strip()
        for part in _MD_PARTS:
            if not parts.get(part):
                raise SpecError(f"{criterion_id}: field {part!r} is missing")
        description = (f"Gegeben {parts['given']} / Wenn {parts['when']} / Dann {parts['then']}")
        criteria.append(Criterion(
            id=criterion_id,
            description=_text(description, f"{criterion_id}.description", MAX_TEXT),
            critical=False,
        ))
    return tuple(criteria)


def load_spec(path: Path) -> Spec:
    """Read and validate a spec file (Markdown export or JSON). Oversized files are rejected before parsing."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SpecError(f"cannot read spec file: {exc.strerror or 'unknown error'}") from None
    if len(raw) > MAX_SPEC_BYTES:
        raise SpecError(f"spec file exceeds {MAX_SPEC_BYTES} bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        raise SpecError("spec file is not valid UTF-8") from None
    if text.lstrip("﻿").lstrip().startswith("---"):
        return parse_markdown_spec(text.lstrip("﻿"))
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise SpecError("spec file is neither factory-spec/v1 Markdown nor JSON") from None
    return parse_spec(data)


def spec_context_item(spec: Spec) -> dict[str, str]:
    """Render the spec as one context item for the model prompt."""
    lines = [f"Ticket: {spec.ticket_id}", f"Intent: {spec.intent}"]
    if spec.non_goals:
        lines.append("Nicht-Ziele:")
        lines.extend(f"- {goal}" for goal in spec.non_goals)
    lines.append("Akzeptanzkriterien:")
    for criterion in spec.criteria:
        marker = " [kritisch]" if criterion.critical else ""
        lines.append(f"- {criterion.id}{marker}: {criterion.description}")
    if spec.context_rules:
        lines.append("Kontextregeln: " + ", ".join(spec.context_rules))
    return {"source": f"{SPEC_VERSION} {spec.ticket_id}", "text": "\n".join(lines)}


def summary(spec: Spec) -> dict[str, Any]:
    return {
        "spec_version": SPEC_VERSION,
        "ticket_id": spec.ticket_id,
        "criteria": len(spec.criteria),
        "critical_criteria": sum(1 for c in spec.criteria if c.critical),
        "non_goals": len(spec.non_goals),
        "context_rules": len(spec.context_rules),
    }
