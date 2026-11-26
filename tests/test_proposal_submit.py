import io
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from pruefstand.proposal_cli import draft_proposals
from pruefstand.proposal_submit import (
    ProposalSubmitError,
    load_and_validate_proposals_doc,
    main,
    resolve_endpoint,
    submit_proposals,
)


def _sample_doc(proposals: list[dict] | None = None) -> dict:
    if proposals is None:
        proposals = [
            {
                "proposal_version": 1,
                "status": "draft",
                "requires_human_approval": True,
                "target": "company-mcp",
                "rule_id": "SEC-001",
                "title": "Review recurring finding pattern: Token in log",
                "summary": "Finding rule SEC-001 recurred across 3 projects.",
                "occurrence_count": 3,
                "distinct_project_count": 3,
                "examples": [
                    {
                        "project": "proj-1",
                        "commit_sha": "0123456789abcdef",
                        "finding_id": "f-1",
                        "title": "Token in log",
                        "category": "security",
                        "severity": "high",
                    }
                ],
            }
        ]
    return {"schema_version": 1, "proposals": proposals}


class ProposalSubmitTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _write_doc(self, doc: dict, name: str = "proposals.json") -> Path:
        path = self.dir / name
        path.write_text(json.dumps(doc), encoding="utf-8")
        return path

    def test_resolve_endpoint_appends_rule_proposals_path_to_base_url(self):
        self.assertEqual(
            resolve_endpoint("http://localhost:8080/"),
            "http://localhost:8080/api/v1/rule-proposals",
        )
        self.assertEqual(
            resolve_endpoint("https://mcp.example/api/v1/rule-proposals"),
            "https://mcp.example/api/v1/rule-proposals",
        )
        with self.assertRaises(ProposalSubmitError):
            resolve_endpoint("ftp://mcp.example")

    def test_rejects_non_draft_or_missing_human_approval(self):
        doc = _sample_doc()
        doc["proposals"][0]["status"] = "published"
        path = self._write_doc(doc)
        with self.assertRaises(ProposalSubmitError):
            load_and_validate_proposals_doc(path)

        doc2 = _sample_doc()
        doc2["proposals"][0]["requires_human_approval"] = False
        path2 = self._write_doc(doc2, "p2.json")
        with self.assertRaises(ProposalSubmitError):
            load_and_validate_proposals_doc(path2)

    def test_dry_run_validates_without_network(self):
        path = self._write_doc(_sample_doc())
        stdout = io.StringIO()
        with patch("urllib.request.urlopen") as mock_open, patch("sys.stdout", stdout):
            code = main([str(path), "--dry-run"])
        self.assertEqual(code, 0)
        mock_open.assert_not_called()
        out = json.loads(stdout.getvalue())
        self.assertTrue(out["dry_run"])
        self.assertEqual(out["rule_ids"], ["SEC-001"])

    def test_empty_proposals_skips_network_call(self):
        with patch("urllib.request.urlopen") as mock_open:
            result = submit_proposals(_sample_doc([]), url="http://localhost:8080", token="tok")
        self.assertEqual(result, [])
        mock_open.assert_not_called()

    def test_submits_drafted_proposals_to_company_mcp_http_server(self):
        received: dict = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                received["path"] = self.path
                received["token"] = self.headers.get("X-Company-Mcp-Token")
                received["tenant"] = self.headers.get("X-Tenant-Id")
                received["body"] = json.loads(self.rfile.read(length).decode("utf-8"))
                resp = json.dumps([{"id": "11111111-1111-1111-1111-111111111111", "state": "OPEN"}]).encode("utf-8")
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

            def log_message(self, format, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # Verify full chain: draft_proposals() -> proposals.json -> submit_proposals()
            report_paths = []
            for i in range(3):
                rp = self.dir / f"r{i}.json"
                rp.write_text(json.dumps({
                    "schema_version": 2, "project": f"proj-{i}", "commit_sha": f"{i:016x}", "rule_version": "v1",
                    "findings": [{
                        "id": f"f-{i}", "rule_id": "SEC-042", "file": "a.py", "line": 3,
                        "category": "security", "severity": "high", "confidence": 0.9,
                        "title": "Secret leaked", "explanation": "bad", "evidence": "x", "status": "open",
                    }],
                }), encoding="utf-8")
                report_paths.append(rp)
            doc = {"schema_version": 1, "proposals": draft_proposals(report_paths)}
            path = self._write_doc(doc)

            base_url = f"http://127.0.0.1:{server.server_port}"
            stdout = io.StringIO()
            with patch("sys.stdout", stdout):
                code = main([
                    str(path), "--url", base_url, "--token", "svc-secret-123",
                    "--tenant-id", "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                ])
            self.assertEqual(code, 0)
            self.assertEqual(received["path"], "/api/v1/rule-proposals")
            self.assertEqual(received["token"], "svc-secret-123")
            self.assertEqual(received["tenant"], "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
            self.assertEqual(received["body"]["sourceSystem"], "pruefstand")
            self.assertEqual(received["body"]["proposals"][0]["rule_id"], "SEC-042")
            out = json.loads(stdout.getvalue())
            self.assertEqual(out["submitted"], 1)
        finally:
            server.shutdown()
            server.server_close()

    def test_http_error_returns_exit_code_2(self):
        class FailHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b'{"error":"unauthorized"}')

            def log_message(self, format, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), FailHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            path = self._write_doc(_sample_doc())
            stderr = io.StringIO()
            with patch("sys.stderr", stderr):
                code = main([str(path), "--url", f"http://127.0.0.1:{server.server_port}", "--token", "bad"])
            self.assertEqual(code, 2)
            self.assertIn("HTTP 401", stderr.getvalue())
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
