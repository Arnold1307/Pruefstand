"""Classify component licenses in a CycloneDX SBOM. Offline, with no CVE lookup."""

from __future__ import annotations

import re
from datetime import date

_ALLOWED = frozenset({
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "Python-2.0",
})
_COPYLEFT_TOKENS = ("AGPL", "LGPL", "GPL", "SSPL")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_iso_date(value: str) -> date:
    if not isinstance(value, str) or _ISO_DATE.fullmatch(value) is None:
        raise ValueError("date must be YYYY-MM-DD")
    return date.fromisoformat(value)


def evaluate_license(sbom: dict, exceptions: list[dict], today: date) -> list[dict]:
    """Return license findings. HIGH is reported; CRITICAL blocks the CLI."""
    components = sbom.get("components") if isinstance(sbom, dict) else None
    if not isinstance(components, list):
        return []
    waivers = exceptions if isinstance(exceptions, list) else []
    findings = []
    for component in components:
        if not isinstance(component, dict):
            continue
        expression = _expression(component)
        if _is_copyleft(expression) or (expression != "NOASSERTION" and expression not in _ALLOWED):
            finding = _finding(component, expression, "CRITICAL", _critical_message(expression))
        elif expression == "NOASSERTION":
            finding = _finding(component, expression, "HIGH", "license is missing or NOASSERTION")
        else:
            continue
        if not _waived(component, waivers, today):
            findings.append(finding)
    return findings


def _expression(component: dict) -> str:
    licenses = component.get("licenses")
    if not isinstance(licenses, list) or not licenses or not isinstance(licenses[0], dict):
        return "NOASSERTION"
    expression = licenses[0].get("expression")
    if not isinstance(expression, str) or not expression:
        return "NOASSERTION"
    return expression


def _is_copyleft(expression: str) -> bool:
    """True when GPL, AGPL, LGPL, or SSPL is an expression prefix or a token prefix."""
    for identifier in re.findall(r"[A-Za-z0-9][A-Za-z0-9.+-]*", expression):
        if any(identifier.startswith(token) for token in _COPYLEFT_TOKENS):
            return True
    return False


def _critical_message(expression: str) -> str:
    if _is_copyleft(expression):
        return "copyleft license is blocked"
    return "license is not on the allowlist"


def _finding(component: dict, expression: str, severity: str, message: str) -> dict:
    return {
        "severity": severity,
        "component": _label(component),
        "license": expression,
        "message": message,
    }


def _label(component: dict) -> str:
    name = component.get("name")
    if isinstance(name, str) and name:
        return name
    bom_ref = component.get("bom-ref")
    if isinstance(bom_ref, str) and bom_ref:
        return bom_ref
    return "<unnamed>"


def _identifiers(component: dict) -> set[str]:
    found = set()
    for key in ("name", "bom-ref"):
        value = component.get(key)
        if isinstance(value, str) and value:
            found.add(value)
    return found


def _waived(component: dict, exceptions: list[dict], today: date) -> bool:
    identifiers = _identifiers(component)
    if not identifiers:
        return False
    for item in exceptions:
        if isinstance(item, dict) and _exception_waives(item, identifiers, today):
            return True
    return False


def _exception_waives(item: dict, identifiers: set[str], today: date) -> bool:
    target = item.get("component")
    if not isinstance(target, str) or target not in identifiers:
        return False
    owner = item.get("owner")
    if not isinstance(owner, str) or not owner.strip():
        return False
    reason = item.get("reason")
    if not isinstance(reason, str) or len(reason) < 10:
        return False
    try:
        expires = parse_iso_date(item.get("expires"))
    except ValueError:
        return False
    return expires > today
