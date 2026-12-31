"""Architekturregeln und Importprüfung (Phase 4, Task 12).

Prüft geänderte Python-Dateien mittels Python AST (ast.parse) auf Einhaltung
architektonischer Schnittstellen und verbotener Modul-Importe.
"""

from __future__ import annotations

import ast
import hashlib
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


def _finding_id(rule_id: str, path: str, line: int, module: str) -> str:
    digest = hashlib.sha256(f"{rule_id}|{path}|{line}|{module}".encode("utf-8")).hexdigest()
    return f"PS-ARCH-{digest[:12]}"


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
                                "id": _finding_id(rule_id, rel_path, lineno, alias.name),
                                "rule_id": rule_id,
                                "status": "open",
                                "confidence": 1.0,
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
                            "id": _finding_id(rule_id, rel_path, lineno, node.module),
                            "rule_id": rule_id,
                            "status": "open",
                            "confidence": 1.0,
                            "category": "architecture",
                            "severity": severity,
                            "title": f"Forbidden import of '{node.module}' in '{rel_path}'",
                            "file": rel_path,
                            "line": lineno,
                            "evidence": evidence,
                            "explanation": message or f"Import '{node.module}' is forbidden by rule '{rule_id}'",
                        })

    return findings


def module_name(rel_path: str) -> str:
    """Map a repo-relative .py path to a dotted module name (src/ prefix and __init__ dropped)."""
    parts = list(PurePosixPath(rel_path).with_suffix("").parts)
    if parts and parts[0] == "src":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def import_edges(
    root: Path | str,
    rel_paths: list[str],
    package: str = "pruefstand",
) -> tuple[set[tuple[str, str]], list[str]]:
    """Return (edges, unchecked) for Python files under root.

    Edges are (importer, imported) pairs whose imported module lies in ``package``.
    Relative imports are resolved against the file's package. Files that do not
    parse are returned in ``unchecked`` instead of being skipped silently.
    """
    base = Path(root)
    edges: set[tuple[str, str]] = set()
    unchecked: list[str] = []
    for rel in rel_paths:
        if not rel.endswith(".py"):
            continue
        path = base / rel
        if not path.is_file():
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=rel)
        except SyntaxError:
            unchecked.append(rel)
            continue

        importer = module_name(rel)
        is_package_init = PurePosixPath(rel).name == "__init__.py"
        own_parts = importer.split(".") if is_package_init else importer.split(".")[:-1]

        targets: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                targets.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    keep = len(own_parts) - (node.level - 1)
                    if keep <= 0:
                        continue
                    anchor = own_parts[:keep] + ([node.module] if node.module else [])
                    if node.module:
                        targets.append(".".join(anchor))
                    else:
                        targets.extend(".".join(anchor + [alias.name]) for alias in node.names)
                elif node.module:
                    targets.append(node.module)

        for target in targets:
            if target == package or target.startswith(package + "."):
                edges.add((importer, target))
    return edges, unchecked
