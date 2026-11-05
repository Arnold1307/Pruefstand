"""Review-Maßstab aus einer ``factory-spec/v1``-Spezifikation (MVP-Entscheidung, Abschnitt 4).

The spec is data, not instructions: its text is only passed to the model as a JSON context item and is
checked for secrets like every other context item. Parsing is strict about the fields Prüfstand uses.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SPEC_VERSION = "factory-spec/v1"
MAX_SPEC_BYTES = 200_000
MAX_CRITERIA = 100
MAX_TEXT = 2_000
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class SpecError(ValueError):
    """The spec is missing, too large, not JSON, or does not match factory-spec/v1."""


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


def _text(value: Any, field_name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SpecError(f"{field_name} must be a non-empty string")
    if len(value) > limit:
        raise SpecError(f"{field_name} exceeds {limit} characters")
    if _CONTROL.search(value):
        raise SpecError(f"{field_name} contains control characters")
    return value.strip()


def parse_spec(data: Any) -> Spec:
    """Validate a decoded factory-spec/v1 object and return it."""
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


def load_spec(path: Path) -> Spec:
    """Read and validate a spec file. Oversized or non-JSON files are rejected before parsing."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SpecError(f"cannot read spec file: {exc.strerror or 'unknown error'}") from None
    if len(raw) > MAX_SPEC_BYTES:
        raise SpecError(f"spec file exceeds {MAX_SPEC_BYTES} bytes")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise SpecError("spec file is not valid UTF-8 JSON") from None
    return parse_spec(data)


def spec_context_item(spec: Spec) -> dict[str, str]:
    """Render the spec as one context item for the model prompt."""
    lines = [f"Ticket: {spec.ticket_id}", f"Intent: {spec.intent}", "Akzeptanzkriterien:"]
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
        "context_rules": len(spec.context_rules),
    }
