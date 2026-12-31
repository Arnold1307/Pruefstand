"""Review-Maßstab aus einer ``factory-spec/v1``-Spezifikation (MVP-Entscheidung, Abschnitt 4).

The Markdown export (what SpecLab produces) is parsed and checked by the shared ``sdlc-contracts`` package,
so every consumer reports the same error codes (Spec A-4/A-5). This module maps the parsed spec onto the
review model and keeps Pipeline's input limits.

The JSON encoding (``docs/SPEC.md``) is deprecated: it is still read and mapped onto the same model, but
``parse_spec`` emits a ``DeprecationWarning``.

The spec is data, not instructions: its text is only passed to the model as a context item and is
checked for secrets like every other context item.
"""

from __future__ import annotations

import json
import re
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SPEC_VERSION = "factory-spec/v1"
MAX_SPEC_BYTES = 200_000
MAX_CRITERIA = 100
MAX_NON_GOALS = 50
MAX_TEXT = 2_000
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class SpecError(ValueError):
    """The spec is missing, too large, malformed, or does not match factory-spec/v1.

    Messages from the shared parser start with its error code, e.g. ``CHECKSUM_MISMATCH``.
    """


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
    """Validate a decoded factory-spec/v1 JSON object and return it. Deprecated: use the Markdown export."""
    warnings.warn(
        "factory-spec als JSON ist veraltet; factory-spec/v1 als Markdown-Export verwenden",
        DeprecationWarning, stacklevel=2)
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


def parse_markdown_spec(text: str) -> Spec:
    """Validate a factory-spec/v1 Markdown export with sdlc-contracts and map it onto ``Spec``.

    Only approved specs are accepted: a draft fails with ``NOT_APPROVED``. Every other failure carries the
    shared parser's error code in the message. The contracts package is loaded here and not at import time:
    a repository that only wants the diff scan does not need it.
    """
    try:
        from sdlc_contracts.factory_spec import FactorySpecError, parse as parse_factory_spec
    except ImportError:
        raise SpecError("Markdown specs need the package sdlc-contracts (pip install, see docs/SPEC.md)") from None
    try:
        parsed = parse_factory_spec(text).require_approved()
    except FactorySpecError as exc:
        raise SpecError(str(exc)) from exc

    if len(parsed.acceptance_criteria) > MAX_CRITERIA:
        raise SpecError(f"more than {MAX_CRITERIA} criteria")
    if len(parsed.non_goals) > MAX_NON_GOALS:
        raise SpecError(f"## Nicht-Ziele exceeds {MAX_NON_GOALS} entries")

    criteria = tuple(
        Criterion(
            id=item.id,
            description=_text(f"Gegeben {item.given}; wenn {item.when}; dann {item.then}",
                              f"{item.id}.description", MAX_TEXT),
            critical=item.critical,
        )
        for item in parsed.acceptance_criteria
    )
    return Spec(
        ticket_id=_text(parsed.ref, "ref", 100),
        intent=_text(parsed.goal, "## Ziel", MAX_TEXT),
        criteria=criteria,
        non_goals=tuple(_text(goal, "## Nicht-Ziele", MAX_TEXT) for goal in parsed.non_goals),
    )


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
    return parse_spec_text(text)


def parse_spec_text(text: str) -> Spec:
    """Validate the text of a spec, Markdown export or JSON."""
    if len(text.encode("utf-8")) > MAX_SPEC_BYTES:
        raise SpecError(f"spec file exceeds {MAX_SPEC_BYTES} bytes")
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
