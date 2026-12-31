"""Parses external SARIF documents from third-party tools (e.g. Gitleaks, Semgrep).

Normalizes findings to the internal format while strictly ensuring that
raw secret text or token values are never extracted or stored.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .sarif import _sanitize_text


def normalize_sarif(path: Path | str) -> list[dict[str, Any]]:
    """Load and normalize an external SARIF report into standard finding dicts.

    Each finding contains:
        - rule_id (str)
        - file (str)
        - line (int | None)
        - category (str)

    Secret text and snippets from the source SARIF are never retained.
    """
    file_path = Path(path)
    if not file_path.is_file():
        return []

    try:
        content = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    if not isinstance(content, dict):
        return []

    runs = content.get("runs", [])
    if not isinstance(runs, list):
        return []

    normalized_findings: list[dict[str, Any]] = []

    for run in runs:
        if not isinstance(run, dict):
            continue

        driver_name = run.get("tool", {}).get("driver", {}).get("name", "").lower()
        results = run.get("results", [])
        if not isinstance(results, list):
            continue

        for result in results:
            if not isinstance(result, dict):
                continue

            rule_id = str(result.get("ruleId") or result.get("rule", {}).get("id") or "external-finding")

            # Extract location
            file_name = "unknown"
            line_number: int | None = None

            locations = result.get("locations", [])
            if isinstance(locations, list) and locations:
                first_loc = locations[0]
                if isinstance(first_loc, dict):
                    phys = first_loc.get("physicalLocation", {})
                    if isinstance(phys, dict):
                        artifact = phys.get("artifactLocation", {})
                        if isinstance(artifact, dict):
                            raw_uri = str(artifact.get("uri", "unknown"))
                            if raw_uri.startswith("file://"):
                                raw_uri = raw_uri[7:]
                            file_name = raw_uri

                        region = phys.get("region", {})
                        if isinstance(region, dict):
                            raw_line = region.get("startLine")
                            if isinstance(raw_line, int) and not isinstance(raw_line, bool) and raw_line >= 1:
                                line_number = raw_line

            # Determine category: secret scanners and security tools
            category = "security"
            if "gitleaks" in driver_name or "secret" in rule_id.lower() or "token" in rule_id.lower():
                category = "security"

            # Create clean finding without any snippet or raw secret content
            finding = {
                "rule_id": rule_id,
                "file": file_name,
                "line": line_number,
                "category": category,
            }
            normalized_findings.append(finding)

    return normalized_findings
