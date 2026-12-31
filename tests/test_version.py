import tomllib
import unittest
from pathlib import Path

import pruefstand

ROOT = Path(__file__).resolve().parent.parent


class VersionTests(unittest.TestCase):
    def test_package_and_pyproject_versions_match(self):
        with (ROOT / "pyproject.toml").open("rb") as handle:
            declared = tomllib.load(handle)["project"]["version"]
        self.assertEqual(pruefstand.__version__, declared)

    def test_changelog_has_entry_for_current_version(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f"## [{pruefstand.__version__}]", changelog)

    def test_build_system_and_packaging_configured(self):
        with (ROOT / "pyproject.toml").open("rb") as handle:
            config = tomllib.load(handle)
        self.assertIn("build-system", config)
        self.assertEqual(config["build-system"]["build-backend"], "setuptools.build_meta")
        self.assertIn("tool", config)
        self.assertIn("setuptools", config["tool"])
        self.assertEqual(config["tool"]["setuptools"]["packages"]["find"]["where"], ["src"])


if __name__ == "__main__":
    unittest.main()
