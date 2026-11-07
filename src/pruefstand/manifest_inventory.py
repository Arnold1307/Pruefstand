"""Inventory direct Maven and npm names from manifest text.

Versions are copied from the manifest. Parent POMs are not read, lockfiles are
not resolved, and nothing is downloaded.
"""

from __future__ import annotations

import copy
import json
import re
# Reason: DTD and entity declarations are refused in maven_components before parsing;
# defusedxml would be a new dependency, which CLAUDE.md forbids.
import xml.etree.ElementTree as ElementTree  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml


_PLAIN_VERSION = re.compile(r"^\d+(?:\.\d+){1,3}(?:[-+][0-9A-Za-z.-]+)?$")
_NPM_OMITTED_PREFIXES = ("file:", "link:", "workspace:", "git", "http")
_UNSAFE_XML = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)", re.IGNORECASE)


def maven_components(pom_text: str) -> list[dict]:
    if _UNSAFE_XML.search(pom_text):
        raise ValueError("pom.xml declares a DTD or entities; refusing to parse it")
    root = ElementTree.fromstring(pom_text)
    parents = {child: node for node in root.iter() for child in list(node)}
    components: list[dict] = []
    for node in root.iter():
        if _local_name(node.tag) != "dependencies":
            continue
        if _has_ancestor(node, parents, "dependencyManagement"):
            continue
        for child in list(node):
            if _local_name(child.tag) != "dependency":
                continue
            component = _maven_dependency(child)
            if component is not None:
                components.append(component)
    return components


def npm_components(package_text: str) -> list[dict]:
    document = json.loads(package_text)
    if not isinstance(document, dict):
        return []
    components: list[dict] = []
    for field in ("dependencies", "devDependencies"):
        entries = document.get(field)
        if not isinstance(entries, dict):
            continue
        for name, spec in entries.items():
            if not isinstance(name, str) or not name or not isinstance(spec, str):
                continue
            component = _npm_dependency(name, spec)
            if component is not None:
                components.append(component)
    return components


def merge_components(sbom: dict, extra: list[dict]) -> dict:
    merged = copy.deepcopy(sbom)
    components = merged.get("components")
    if not isinstance(components, list):
        components = []
        merged["components"] = components
    seen = {
        item.get("bom-ref")
        for item in components
        if isinstance(item, dict)
    }
    added: list[str] = []
    for component in extra:
        if not isinstance(component, dict):
            continue
        ref = component.get("bom-ref")
        if not isinstance(ref, str) or ref in seen:
            continue
        components.append(copy.deepcopy(component))
        seen.add(ref)
        added.append(ref)
    dependencies = merged.get("dependencies")
    if isinstance(dependencies, list) and dependencies and isinstance(dependencies[0], dict):
        depends_on = dependencies[0].get("dependsOn")
        if not isinstance(depends_on, list):
            depends_on = []
            dependencies[0]["dependsOn"] = depends_on
        for ref in added:
            if ref not in depends_on:
                depends_on.append(ref)
    return merged


def _maven_dependency(element: ElementTree.Element) -> dict | None:
    artifact = _child_text(element, "artifactId")
    if not artifact:
        return None
    group = _child_text(element, "groupId")
    version = _child_text(element, "version")
    ref = f"pkg:maven/{group}/{artifact}"
    if version:
        ref = f"{ref}@{version}"
    return _library(artifact, "maven", ref, version)


def _npm_dependency(name: str, spec: str) -> dict | None:
    text = spec.strip()
    if text.startswith(_NPM_OMITTED_PREFIXES):
        return None
    candidate = text[1:].strip() if text[:1] in {"^", "~"} else text
    version = candidate if _PLAIN_VERSION.fullmatch(candidate) else ""
    ref = f"pkg:npm/{name}@{version}" if version else f"pkg:npm/{name}"
    return _library(name, "npm", ref, version)


def _library(name: str, ecosystem: str, ref: str, version: str) -> dict:
    component: dict = {"type": "library", "name": name}
    if version:
        component["version"] = version
    component["bom-ref"] = ref
    component["purl"] = ref
    component["properties"] = [
        {"name": "pruefstand:resolution-status", "value": "unresolved-direct-dependency"},
        {"name": "pruefstand:ecosystem", "value": ecosystem},
    ]
    return component


def _child_text(element: ElementTree.Element, name: str) -> str:
    for child in list(element):
        if _local_name(child.tag) == name:
            return (child.text or "").strip()
    return ""


def _has_ancestor(element: ElementTree.Element, parents: dict, ancestor: str) -> bool:
    current = parents.get(element)
    while current is not None:
        if _local_name(current.tag) == ancestor:
            return True
        current = parents.get(current)
    return False


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
