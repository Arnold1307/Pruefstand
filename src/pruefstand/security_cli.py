"""Create a small CycloneDX inventory from the project's declared metadata."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from . import __version__
from .license_policy import evaluate_license, parse_iso_date
from .manifest_inventory import maven_components, merge_components, npm_components


def create_sbom(project_file: Path) -> dict:
    metadata = tomllib.loads(project_file.read_text(encoding="utf-8"))
    project = metadata.get("project")
    if not isinstance(project, dict) or not project.get("name") or not project.get("version"):
        raise ValueError("pyproject.toml must declare project.name and project.version")
    name, version = project["name"], project["version"]
    components = [{
        "type": "application",
        "bom-ref": f"pkg:pypi/{name}@{version}",
        "name": name,
        "version": version,
        "purl": f"pkg:pypi/{name}@{version}",
        "licenses": ([{"expression": project["license"]}]
                     if isinstance(project.get("license"), str) and project["license"] else []),
        "properties": [{"name": "pruefstand:license-status",
                        "value": "declared" if project.get("license") else "NOASSERTION"}],
    }]
    for dependency in project.get("dependencies", []):
        match = re.match(r"\s*([A-Za-z0-9_.-]+)", dependency)
        if not match:
            raise ValueError("could not parse a declared dependency name")
        dep_name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
        dep_ref = f"pkg:pypi/{dep_name}"
        components.append({"type": "library", "name": dep_name,
                           "bom-ref": dep_ref, "purl": dep_ref,
                           "properties": [{"name": "pruefstand:resolution-status",
                                           "value": "unresolved-direct-dependency"}]})
    return {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "metadata": {"timestamp": datetime.now(timezone.utc).isoformat(),
                     "tools": {"components": [{"type": "application", "name": "pruefstand-sbom",
                                                 "version": __version__}]},
                     "component": components[0]},
        "components": components,
        "dependencies": [{"ref": components[0]["bom-ref"],
                          "dependsOn": [x["bom-ref"] for x in components[1:]]}],
    }


def validate_sbom(sbom: dict) -> list[str]:
    """Validate the minimal CycloneDX contract and report unresolved components.

    The returned warnings are deliberately not a clean-scan assertion: this
    generator inventories declared metadata and does not resolve a lockfile.
    """
    if not isinstance(sbom, dict) or sbom.get("bomFormat") != "CycloneDX":
        raise ValueError("SBOM must use the CycloneDX format")
    if sbom.get("specVersion") != "1.5":
        raise ValueError("SBOM must declare CycloneDX specVersion 1.5")
    components = sbom.get("components")
    if not isinstance(components, list) or not any(
        isinstance(item, dict) and item.get("type") == "application" for item in components
    ):
        raise ValueError("SBOM must contain an application component")
    return [
        f"unresolved dependency: {item.get('name', '<unnamed>')}"
        for item in components
        if isinstance(item, dict)
        and any(prop.get("name") == "pruefstand:resolution-status"
                and prop.get("value") == "unresolved-direct-dependency"
                for prop in item.get("properties", []) if isinstance(prop, dict))
    ]


def _iso_date(value: str) -> date:
    try:
        return parse_iso_date(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _read_exceptions(path: Path | None) -> list[dict]:
    if path is None or not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("exceptions"), list):
        raise ValueError("exceptions file must contain an exceptions list")
    return payload["exceptions"]


def _run_license_check(output: Path, exceptions_file: Path | None, today: date) -> int:
    try:
        sbom = json.loads(output.read_text(encoding="utf-8"))
        if not isinstance(sbom, dict):
            raise ValueError("SBOM must be a JSON object")
        exceptions = _read_exceptions(exceptions_file)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        print("unreadable input", file=sys.stderr)
        return 2
    findings = evaluate_license(sbom, exceptions, today)
    for finding in findings:
        print(json.dumps(finding, ensure_ascii=False))
    if any(item.get("severity") == "CRITICAL" for item in findings):
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a CycloneDX SBOM from pyproject.toml metadata.")
    parser.add_argument("--project-file", type=Path, default=Path("pyproject.toml"))
    parser.add_argument("--pom", type=Path, help="optional pom.xml; inventory direct Maven dependencies")
    parser.add_argument("--package-json", type=Path, help="optional package.json; inventory direct npm dependencies")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--validate", action="store_true", help="validate an existing CycloneDX file instead of generating one")
    parser.add_argument("--license-check", action="store_true", help="check an existing SBOM against the offline license policy")
    parser.add_argument("--exceptions", type=Path, help="optional waiver file; a missing file waives nothing")
    parser.add_argument("--today", type=_iso_date, help="ISO date YYYY-MM-DD used for exception expiry")
    args = parser.parse_args()
    if args.license_check:
        return _run_license_check(args.output, args.exceptions, args.today or date.today())
    if args.validate:
        sbom = json.loads(args.output.read_text(encoding="utf-8"))
        warnings = validate_sbom(sbom)
        for warning in warnings:
            print(f"WARNING: {warning}")
        return 0
    loaded: list[tuple[str, str]] = []
    for kind, path in (("maven", args.pom), ("npm", args.package_json)):
        if path is None:
            continue
        try:
            loaded.append((kind, path.read_text(encoding="utf-8")))
        except (OSError, UnicodeError):
            print("unreadable input", file=sys.stderr)
            return 2
    sbom = create_sbom(args.project_file)
    if loaded:
        extra: list[dict] = []
        for kind, text in loaded:
            if kind == "maven":
                try:
                    extra.extend(maven_components(text))
                except (ValueError, SyntaxError):  # ElementTree.ParseError is a SyntaxError
                    print("unsafe or unparsable pom.xml", file=sys.stderr)
                    return 2
            else:
                extra.extend(npm_components(text))
        sbom = merge_components(sbom, extra)
    args.output.write_text(json.dumps(sbom, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
