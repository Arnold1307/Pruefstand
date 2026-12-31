import ast
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pruefstand.manifest_inventory import maven_components
from pruefstand.manifest_inventory import merge_components
from pruefstand.manifest_inventory import npm_components
from pruefstand.security_cli import create_sbom
from pruefstand.security_cli import main


_POM = """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <dependencies>
    <dependency>
      <groupId>com.example</groupId>
      <artifactId>payments</artifactId>
      <version>1.2.3</version>
    </dependency>
    <dependency>
      <groupId>com.example</groupId>
      <version>0.0.1</version>
    </dependency>
  </dependencies>
  <dependencyManagement>
    <dependencies>
      <dependency>
        <groupId>com.example</groupId>
        <artifactId>bom-only</artifactId>
        <version>9.0.0</version>
      </dependency>
    </dependencies>
  </dependencyManagement>
</project>
"""

_PACKAGE = json.dumps({
    "dependencies": {
        "left-pad": "^1.2.3",
        "local-tool": "file:../local-tool",
        "range-lib": ">=1.2.3",
    },
    "devDependencies": {
        "typescript": "~5.4.2",
    },
    "peerDependencies": {
        "react": "^18.0.0",
    },
    "optionalDependencies": {
        "fsevents": "^2.3.3",
    },
})

_UNRESOLVED = "unresolved-direct-dependency"


class ManifestInventoryTests(unittest.TestCase):
    def test_pom_dependency_becomes_one_unresolved_maven_component(self):
        components = maven_components(_POM)
        self.assertEqual(components, [{
            "type": "library",
            "name": "payments",
            "version": "1.2.3",
            "bom-ref": "pkg:maven/com.example/payments@1.2.3",
            "purl": "pkg:maven/com.example/payments@1.2.3",
            "properties": [
                {"name": "pruefstand:resolution-status", "value": _UNRESOLVED},
                {"name": "pruefstand:ecosystem", "value": "maven"},
            ],
        }])

    def test_dependency_management_entries_are_ignored(self):
        names = [item["name"] for item in maven_components(_POM)]
        self.assertNotIn("bom-only", names)
        self.assertEqual(names, ["payments"])

    def test_npm_direct_dependencies_keep_plain_versions_and_drop_file_specs(self):
        components = npm_components(_PACKAGE)
        self.assertEqual([item["name"] for item in components], ["left-pad", "range-lib", "typescript"])
        left_pad, range_lib, typescript = components
        self.assertEqual(left_pad["version"], "1.2.3")
        self.assertEqual(left_pad["purl"], "pkg:npm/left-pad@1.2.3")
        self.assertEqual(left_pad["bom-ref"], "pkg:npm/left-pad@1.2.3")
        self.assertEqual(left_pad["properties"], [
            {"name": "pruefstand:resolution-status", "value": _UNRESOLVED},
            {"name": "pruefstand:ecosystem", "value": "npm"},
        ])
        self.assertNotIn("version", range_lib)
        self.assertEqual(range_lib["purl"], "pkg:npm/range-lib")
        self.assertEqual(typescript["version"], "5.4.2")
        self.assertEqual(typescript["properties"][1]["value"], "npm")
        self.assertNotIn("local-tool", [item["name"] for item in components])

    def test_merge_keeps_application_component_and_skips_duplicate_bom_ref(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory) / "pyproject.toml"
            project.write_text(
                '[project]\nname="sample-app"\nversion="1.2.3"\ndependencies=["Requests>=2"]\n',
                encoding="utf-8",
            )
            sbom = create_sbom(project)
        existing_ref = sbom["components"][1]["bom-ref"]
        extra = [
            {
                "type": "library",
                "name": "payments",
                "version": "1.2.3",
                "bom-ref": "pkg:maven/com.example/payments@1.2.3",
                "purl": "pkg:maven/com.example/payments@1.2.3",
                "properties": [],
            },
            {
                "type": "library",
                "name": "duplicate",
                "bom-ref": existing_ref,
                "purl": existing_ref,
                "properties": [],
            },
        ]
        merged = merge_components(sbom, extra)
        self.assertIsNot(merged, sbom)
        self.assertEqual(merged["components"][0]["type"], "application")
        self.assertEqual(merged["components"][0]["name"], "sample-app")
        refs = [item["bom-ref"] for item in merged["components"]]
        self.assertEqual(len(refs), len(set(refs)))
        self.assertEqual(refs.count(existing_ref), 1)
        self.assertIn("pkg:maven/com.example/payments@1.2.3", refs)
        self.assertEqual(merged["dependencies"][0]["dependsOn"].count(existing_ref), 1)
        self.assertIn("pkg:maven/com.example/payments@1.2.3", merged["dependencies"][0]["dependsOn"])
        self.assertEqual(len(sbom["components"]), 2)
        self.assertNotIn("pkg:maven/com.example/payments@1.2.3", sbom["dependencies"][0]["dependsOn"])

    def test_module_source_has_no_network_imports(self):
        source_path = Path(__file__).resolve().parents[1] / "src" / "pruefstand" / "manifest_inventory.py"
        source = source_path.read_text(encoding="utf-8")
        modules: set[str] = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.add(node.module.split(".")[0])
        self.assertTrue(modules.isdisjoint({"urllib", "requests", "socket"}))

    def test_cli_missing_manifest_exits_2_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "pyproject.toml"
            project.write_text('[project]\nname="sample-app"\nversion="1.2.3"\n', encoding="utf-8")
            output = root / "sbom.json"
            code = _run_create([
                "security_cli",
                "--project-file", str(project),
                "--pom", str(root / "missing-pom.xml"),
                "--output", str(output),
            ])
            self.assertEqual(code, 2)
            self.assertFalse(output.exists())

    def test_cli_merges_pom_and_package_json_after_pyproject(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "pyproject.toml"
            project.write_text('[project]\nname="sample-app"\nversion="1.2.3"\n', encoding="utf-8")
            pom = root / "pom.xml"
            package = root / "package.json"
            pom.write_text(_POM, encoding="utf-8")
            package.write_text(_PACKAGE, encoding="utf-8")
            output = root / "sbom.json"
            code = _run_create([
                "security_cli",
                "--project-file", str(project),
                "--pom", str(pom),
                "--package-json", str(package),
                "--output", str(output),
            ])
            sbom = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(sbom["components"][0]["type"], "application")
        refs = [item["bom-ref"] for item in sbom["components"]]
        self.assertEqual(refs[0], "pkg:pypi/sample-app@1.2.3")
        self.assertIn("pkg:maven/com.example/payments@1.2.3", refs)
        self.assertIn("pkg:npm/left-pad@1.2.3", refs)
        self.assertEqual(len(refs), len(set(refs)))


def _run_create(argv: list[str]) -> int:
    with patch("sys.argv", argv):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return main()


if __name__ == "__main__":
    unittest.main()
