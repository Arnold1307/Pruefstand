import ast
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

from pruefstand.license_policy import evaluate_license
from pruefstand.security_cli import main


_TODAY = date(2026, 11, 4)
_KEYS = {"severity", "component", "license", "message"}


def _component(name, expression, bom_ref=None):
    component = {"name": name, "bom-ref": bom_ref or f"pkg:{name}"}
    if expression is None:
        return component
    component["licenses"] = [{"expression": expression}]
    return component


class LicensePolicyTests(unittest.TestCase):
    def test_mit_and_apache_produce_no_critical_finding(self):
        sbom = {"components": [
            _component("mit-lib", "MIT"),
            _component("apache-lib", "Apache-2.0"),
            _component("bsd2-lib", "BSD-2-Clause"),
            _component("bsd3-lib", "BSD-3-Clause"),
            _component("isc-lib", "ISC"),
            _component("python-lib", "Python-2.0"),
        ]}
        findings = evaluate_license(sbom, [], _TODAY)
        self.assertEqual(findings, [])

    def test_gpl_and_unrecognized_license_are_critical(self):
        sbom = {"components": [
            _component("gpl-lib", "GPL-3.0"),
            _component("mixed-lib", "MIT OR GPL-3.0"),
            _component("custom-lib", "Custom-1.0"),
        ]}
        findings = evaluate_license(sbom, [], _TODAY)
        by_name = {item["component"]: item for item in findings}
        self.assertEqual(set(by_name), {"gpl-lib", "mixed-lib", "custom-lib"})
        for name, license_id in (
            ("gpl-lib", "GPL-3.0"),
            ("mixed-lib", "MIT OR GPL-3.0"),
            ("custom-lib", "Custom-1.0"),
        ):
            self.assertEqual(set(by_name[name]), _KEYS)
            self.assertEqual(by_name[name]["severity"], "CRITICAL")
            self.assertEqual(by_name[name]["license"], license_id)
            self.assertTrue(by_name[name]["message"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sbom.json"
            path.write_text(json.dumps({"components": [_component("gpl-lib", "GPL-3.0")]}), encoding="utf-8")
            code, output = _run_cli(path)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output)["severity"], "CRITICAL")

    def test_noassertion_is_high_and_cli_exits_zero(self):
        explicit = evaluate_license({"components": [_component("app", "NOASSERTION")]}, [], _TODAY)
        missing = evaluate_license({"components": [_component("app", None)]}, [], _TODAY)
        for findings in (explicit, missing):
            self.assertEqual(len(findings), 1)
            self.assertEqual(set(findings[0]), _KEYS)
            self.assertEqual(findings[0]["severity"], "HIGH")
            self.assertEqual(findings[0]["license"], "NOASSERTION")
            self.assertNotEqual(findings[0]["severity"], "CRITICAL")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sbom.json"
            original = json.dumps({"components": [_component("app", "NOASSERTION")]})
            path.write_text(original, encoding="utf-8")
            with patch("pruefstand.security_cli.create_sbom") as create_sbom:
                code, output = _run_cli(path, "--today", "2026-11-04")
            create_sbom.assert_not_called()
            self.assertEqual(path.read_text(encoding="utf-8"), original)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["severity"], "HIGH")

    def test_future_exception_waives_only_named_component(self):
        sbom = {"components": [
            _component("waived", "GPL-3.0", "pkg:waived"),
            _component("other", "GPL-3.0", "pkg:other"),
        ]}
        valid = {
            "component": "waived",
            "owner": "legal",
            "reason": "temporary compatibility exception",
            "expires": "2026-12-01",
        }
        findings = evaluate_license(sbom, [valid], _TODAY)
        self.assertEqual([item["component"] for item in findings], ["other"])
        self.assertEqual(findings[0]["severity"], "CRITICAL")

        by_ref = dict(valid, component="pkg:waived")
        findings = evaluate_license(sbom, [by_ref], _TODAY)
        self.assertEqual([item["component"] for item in findings], ["other"])

        expired = dict(valid, expires="2026-11-04")
        findings = evaluate_license(sbom, [expired], _TODAY)
        self.assertEqual([item["component"] for item in findings], ["waived", "other"])

        mismatched = dict(valid, component="someone-else")
        incomplete = dict(valid, reason="too short")
        blank_owner = dict(valid, owner="  ")
        for rejected in (mismatched, incomplete, blank_owner):
            findings = evaluate_license(sbom, [rejected], _TODAY)
            self.assertEqual([item["component"] for item in findings], ["waived", "other"])

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sbom_path = root / "sbom.json"
            exceptions_path = root / "exceptions.json"
            sbom_path.write_text(json.dumps(sbom), encoding="utf-8")
            exceptions_path.write_text(json.dumps({"exceptions": [valid]}), encoding="utf-8")
            code, output = _run_cli(sbom_path, "--exceptions", str(exceptions_path), "--today", "2026-11-04")
            self.assertEqual(code, 1)
            printed = [json.loads(line) for line in output.splitlines()]
            self.assertEqual([item["component"] for item in printed], ["other"])
            missing_code, missing_output = _run_cli(
                sbom_path, "--exceptions", str(root / "absent.json"), "--today", "2026-11-04",
            )
        self.assertEqual(missing_code, 1)
        self.assertEqual(
            [json.loads(line)["component"] for line in missing_output.splitlines()],
            ["waived", "other"],
        )

    def test_check_performs_no_socket_or_http_call(self):
        import pruefstand.license_policy as policy

        source = Path(policy.__file__).read_text(encoding="utf-8")
        self.assertNotIn("urllib", source)
        self.assertNotIn("requests", source)
        modules = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.add(node.module.split(".")[0])
        self.assertTrue(modules.isdisjoint({"urllib", "requests", "socket", "http"}))
        with patch("socket.socket", side_effect=AssertionError("network")):
            findings = evaluate_license({"components": [_component("app", "MIT")]}, [], _TODAY)
        self.assertEqual(findings, [])


def _run_cli(sbom_path: Path, *extra: str) -> tuple[int, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    argv = ["security_cli", "--license-check", "--output", str(sbom_path), *extra]
    with patch("sys.argv", argv):
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main()
    return code, stdout.getvalue()


if __name__ == "__main__":
    unittest.main()
