"""Create a small CycloneDX inventory from the project's declared metadata."""

from __future__ import annotations

import argparse
import json
import re
import tomllib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import __version__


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


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a CycloneDX SBOM from pyproject.toml metadata.")
    parser.add_argument("--project-file", type=Path, default=Path("pyproject.toml"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sbom = create_sbom(args.project_file)
    args.output.write_text(json.dumps(sbom, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
