"""Architekturregeln und Importprüfung (Phase 4, Task 12).

Prüft geänderte Python-Dateien mittels Python AST (ast.parse) auf Einhaltung
architektonischer Schnittstellen und verbotener Modul-Importe.
"""

from __future__ import annotations

import ast
from pathlib import Path, PurePosixPath
import tomllib
from typing import Any


def load_architecture_rules(path: Path | str) -> dict[str, Any]:
    """Load architecture rules from a TOML configuration file."""
    p = Path(path)
    content = p.read_bytes()
    return tomllib.loads(content.decode("utf-8"))


def _file_matches_patterns(rel_path: str, patterns: list[str]) -> bool:
    """Check if relative posix path matches any pattern."""
    target = PurePosixPath(rel_path)
    for pattern in patterns:
        clean_pat = pattern.strip()
        if target.match(clean_pat):
            return True
        if not clean_pat.startswith("**/") and target.match(f"**/{clean_pat}"):
            return True
    return False


def _is_forbidden_import(imported: str, forbidden_list: list[str]) -> bool:
    """Check if an imported module matches or is a submodule of any forbidden entry."""
    for forbidden in forbidden_list:
        clean = forbidden.strip()
        if imported == clean or imported.startswith(clean + "."):
            return True
    return False


def check_architecture(
    changed_files: list[Path | str],
    rules: dict[str, Any],
    repo_root: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Inspect changed files using AST to detect forbidden imports."""
    rule_list: list[dict[str, Any]] = []
    if "rules" in rules and isinstance(rules["rules"], list):
        rule_list.extend(rules["rules"])
    if "layers" in rules and isinstance(rules["layers"], list):
        for layer in rules["layers"]:
            rule_list.append({
                "rule_id": layer.get("rule_id", f"layer-{layer.get('name', 'boundary')}"),
                "path_patterns": layer.get("path_patterns", []),
                "forbidden_imports": layer.get("forbidden_imports", []),
                "message": layer.get("message", f"Layer {layer.get('name')} forbidden import"),
                "severity": layer.get("severity", "high"),
            })

    if not rule_list:
        return []

    repo_path = Path(repo_root).resolve() if repo_root else None
    findings: list[dict[str, Any]] = []

    for file_item in changed_files:
        p = Path(file_item)
        if not p.is_absolute() and repo_path:
            p = repo_path / p

        if not p.is_file() or p.suffix != ".py":
            continue

        if repo_path:
            try:
                rel_path = p.resolve().relative_to(repo_path).as_posix()
            except ValueError:
                rel_path = p.as_posix()
        else:
            rel_path = p.as_posix()

        try:
            content = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        try:
            tree = ast.parse(content, filename=str(p))
        except SyntaxError:
            # Skip invalid syntax cleanly without crashing
            continue

        lines = content.splitlines()

        for rule in rule_list:
            patterns = rule.get("path_patterns", [])
            if not _file_matches_patterns(rel_path, patterns):
                continue

            forbidden_imports = rule.get("forbidden_imports", [])
            rule_id = rule.get("rule_id", "architecture-violation")
            severity = rule.get("severity", "high")
            message = rule.get("message")

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if _is_forbidden_import(alias.name, forbidden_imports):
                            lineno = getattr(node, "lineno", 1)
                            evidence = lines[lineno - 1].strip() if 0 <= lineno - 1 < len(lines) else f"import {alias.name}"
                            findings.append({
                                "rule_id": rule_id,
                                "category": "architecture",
                                "severity": severity,
                                "title": f"Forbidden import of '{alias.name}' in '{rel_path}'",
                                "file": rel_path,
                                "line": lineno,
                                "evidence": evidence,
                                "explanation": message or f"Import '{alias.name}' is forbidden by rule '{rule_id}'",
                            })
                elif isinstance(node, ast.ImportFrom):
                    if node.module and _is_forbidden_import(node.module, forbidden_imports):
                        lineno = getattr(node, "lineno", 1)
                        evidence = lines[lineno - 1].strip() if 0 <= lineno - 1 < len(lines) else f"from {node.module} import ..."
                        findings.append({
                            "rule_id": rule_id,
                            "category": "architecture",
                            "severity": severity,
                            "title": f"Forbidden import of '{node.module}' in '{rel_path}'",
                            "file": rel_path,
                            "line": lineno,
                            "evidence": evidence,
                            "explanation": message or f"Import '{node.module}' is forbidden by rule '{rule_id}'",
                        })

    return findings
