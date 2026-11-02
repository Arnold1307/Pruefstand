import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pruefstand.cli import MAX_REPORT_BYTES, main as validate_main
from pruefstand.scan_cli import MAX_DIFF_CHARS, main as scan_main


class CliInputLimitTests(unittest.TestCase):
    def test_report_cli_rejects_oversized_file_before_json_parse(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.json"
            with path.open("wb") as report_file:
                report_file.truncate(MAX_REPORT_BYTES + 1)
            stderr = io.StringIO()
            with patch("sys.argv", ["pruefstand", str(path)]), contextlib.redirect_stderr(stderr):
                result = validate_main()
            self.assertEqual(result, 2)
            self.assertIn("exceeds", stderr.getvalue())

    def test_scan_cli_rejects_oversized_diff_before_full_read(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.diff"
            with path.open("w", encoding="utf-8") as diff_file:
                diff_file.truncate(MAX_DIFF_CHARS + 1)
            stderr = io.StringIO()
            argv = ["pruefstand-scan", str(path), "--project", "p", "--commit", "abcdef0"]
            with patch("sys.argv", argv), contextlib.redirect_stderr(stderr):
                result = scan_main()
            self.assertEqual(result, 2)
            self.assertIn("exceeds", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
