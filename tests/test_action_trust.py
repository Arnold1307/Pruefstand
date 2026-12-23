"""Die Action darf nie ein grünes Gate melden, wenn sie nichts geprüft hat.

Die Fälle laufen gegen echte Wegwerf-Repositories, weil der Fehler (flacher Checkout) nur dort sichtbar war.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pruefstand.report import validate_report

ROOT = Path(__file__).resolve().parents[1]
FAKE_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"
SPEC = {
    "spec_version": "factory-spec/v1", "ticket_id": "SPEC-21", "intent": "Kein doppelter Checkout",
    "acceptance_criteria": [{"id": "AK-1", "description": "Doppelte Anfrage liefert 409", "critical": True}],
}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false",
         "-c", "commit.gpgsign=false", *args],
        cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


class ActionTrustTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.origin = self.tmp / "origin"
        self.origin.mkdir()
        git(self.origin, "init", "-q", "-b", "main")
        self.commit("src/a.py", "x = 1\n", "base")
        git(self.origin, "checkout", "-q", "-b", "feat")

    def commit(self, path: str, text: str, message: str = "change") -> None:
        target = self.origin / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "-q", "-m", message)

    def checkout(self, *args: str) -> Path:
        target = self.tmp / "work"
        git(self.tmp, "clone", "-q", *args, "--branch", "feat", self.origin.as_uri(), str(target))
        return target

    def run_action(self, repo: Path, **env: str):
        out = self.tmp / "out"
        out.mkdir(exist_ok=True)
        full = {key: value for key, value in os.environ.items()
                if not key.startswith(("INPUT_", "GITHUB_", "PRUEFSTAND_", "COMPANY_BRAIN_"))}
        full |= {
            "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1",
            "GITHUB_BASE_REF": "main", "GITHUB_SHA": git(repo, "rev-parse", "HEAD"),
            "GITHUB_REPOSITORY": "team/app",
            "GITHUB_OUTPUT": str(out / "output.txt"), "GITHUB_STEP_SUMMARY": str(out / "summary.md"),
            "INPUT_REPORT_OUTPUT": str(out / "report.json"), "INPUT_SARIF_OUTPUT": str(out / "r.sarif"),
            "INPUT_CHANGE_DOC_OUTPUT": str(out / "change.md"), "INPUT_REVIEWS_OUTPUT": str(out / "reviews.json"),
        } | env
        done = subprocess.run([sys.executable, "-m", "pruefstand.action_runner"], cwd=repo, env=full,
                              capture_output=True, text=True, encoding="utf-8")

        def read(name: str) -> str:
            path = out / name
            return path.read_text(encoding="utf-8") if path.is_file() else ""

        return done, read

    def test_shallow_checkout_is_not_a_passed_gate(self):
        self.commit("src/b.py", f'KEY = "{FAKE_KEY}"\n')
        done, read = self.run_action(self.checkout("--depth", "1"))
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("gate-passed=false", read("output.txt"))
        self.assertIn("fetch-depth: 0", read("summary.md"))
        self.assertIn("Nicht geprüft", read("summary.md"))
        self.assertEqual(read("report.json"), "", "ohne Prüfung darf kein leerer Bericht entstehen")

    def test_missing_diff_file_is_an_error(self):
        done, read = self.run_action(self.checkout(), INPUT_DIFF_FILE="gibt-es-nicht.diff")
        self.assertEqual(done.returncode, 2)
        self.assertIn("gate-passed=false", read("output.txt"))

    def test_full_checkout_finds_the_secret_and_never_prints_it(self):
        self.commit("src/b.py", f'KEY = "{FAKE_KEY}"\n')
        done, read = self.run_action(self.checkout(), INPUT_FAIL_ON_FINDINGS="true")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("src/b.py:1", read("summary.md"))
        for name in ("report.json", "summary.md", "change.md", "r.sarif"):
            self.assertNotIn(FAKE_KEY, read(name))

    def test_change_doc_lists_the_changed_files(self):
        self.commit("src/b.py", "y = 2\n")
        _, read = self.run_action(self.checkout())
        self.assertIn("b.py", read("change.md"))

    def test_agent_command_really_runs(self):
        """Der Aufruf scheiterte früher an einem TypeError und stand nur in einem HTML-Kommentar."""
        self.commit("src/b.py", "y = 2\n")
        repo = self.checkout()
        for command, expected in (("review", "Review im Detail"), ("describe", "Review im Detail")):
            with self.subTest(command):
                (self.tmp / "out" / "summary.md").unlink(missing_ok=True)
                _, read = self.run_action(repo, INPUT_COMMAND=command)
                self.assertIn(expected, read("summary.md"))
                self.assertNotIn("nicht ausgeführt", read("summary.md"))

    def test_failed_agent_command_and_missing_config_are_visible(self):
        self.commit("src/b.py", "y = 2\n")
        _, read = self.run_action(self.checkout(), INPUT_CONFIG_PATH="fehlt.toml")
        self.assertIn("Befehl `review` nicht ausgeführt", read("summary.md"))

    def test_output_folders_are_created(self):
        self.commit("src/b.py", "y = 2\n")
        done, read = self.run_action(self.checkout(), INPUT_REPORT_OUTPUT=str(self.tmp / "out/neu/report.json"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(read("neu/report.json"))

    def test_unusable_spec_blocks_the_gate_visibly(self):
        self.commit("spec.md", "---\nformat: factory-spec/v1\n---\nkaputt\n")
        done, read = self.run_action(self.checkout(), INPUT_SPEC_PATH="spec.md", INPUT_FAIL_ON_FINDINGS="true")
        self.assertEqual(done.returncode, 1)
        self.assertIn("gate-passed=false", read("output.txt"))
        self.assertIn("Anforderungsabgleich", read("summary.md"))

    def test_uncovered_critical_criterion_is_a_valid_finding_and_blocks_on_request(self):
        self.commit("spec.json", json.dumps(SPEC))
        repo = self.checkout()
        done, read = self.run_action(repo, INPUT_SPEC_PATH="spec.json", INPUT_FAIL_ON_FINDINGS="true")
        self.assertEqual(done.returncode, 0, done.stderr)
        report = validate_report(json.loads(read("report.json")))
        self.assertEqual([f["rule_id"] for f in report["findings"]], ["uncovered-critical-criterion"])
        done, _ = self.run_action(repo, INPUT_SPEC_PATH="spec.json", INPUT_FAIL_ON_FINDINGS="true",
                                  INPUT_BLOCK_ON_CRITICAL_CRITERIA="true")
        self.assertEqual(done.returncode, 1)

    def test_architecture_findings_keep_the_report_contract(self):
        self.commit("architecture.toml", '[[rules]]\nrule_id = "no-os"\npath_patterns = ["src/**"]\nforbidden_imports = ["os"]\n')
        self.commit("src/b.py", "import os\n")
        _, read = self.run_action(self.checkout(), INPUT_ARCHITECTURE_PATH="architecture.toml")
        report = validate_report(json.loads(read("report.json")))
        self.assertEqual([f["category"] for f in report["findings"]], ["architecture"])

    def test_push_run_writes_the_review_entry_for_releaseproof(self):
        self.commit("spec.json", json.dumps(SPEC))
        self.commit("tests/checkout.test.ts", "it('SPEC-21#AK-1 liefert 409', () => {})\n")
        repo = self.checkout()
        _, read = self.push(repo, git(repo, "rev-parse", "origin/main"), INPUT_SPEC_PATH="spec.json")
        reviews = json.loads(read("reviews.json"))
        self.assertEqual(list(reviews), [git(repo, "rev-parse", "HEAD")])
        entry = next(iter(reviews.values()))
        self.assertEqual(entry["criterion_coverage"], [{"criterion_id": "AK-1", "status": "covered"}])

    def test_pull_request_run_writes_no_review_entry(self):
        self.commit("src/b.py", "y = 2\n")
        _, read = self.run_action(self.checkout(), GITHUB_EVENT_NAME="pull_request")
        self.assertEqual(read("reviews.json"), "", "der Merge-Commit steht vor dem Merge nicht fest")

    def test_incomplete_check_writes_no_review_entry(self):
        self.commit("src/b.py", "y = 2\n")
        repo = self.checkout()
        _, read = self.push(repo, git(repo, "rev-parse", "origin/main"), INPUT_SPEC_PATH="fehlt.md")
        self.assertEqual(read("reviews.json"), "")
        self.assertIn("gate-passed=false", read("output.txt"))

    # --- Push: der ganze Push zählt, nicht nur der letzte Commit ---

    def push(self, repo: Path, before: str, **env: str):
        event = self.tmp / "event.json"
        event.write_text(json.dumps({"before": before, "repository": {"default_branch": "main"}}), encoding="utf-8")
        return self.run_action(repo, **({"GITHUB_BASE_REF": "", "GITHUB_EVENT_NAME": "push",
                                         "GITHUB_REF": "refs/heads/feat", "GITHUB_REF_NAME": "feat",
                                         "GITHUB_EVENT_PATH": str(event)} | env))

    def test_push_checks_every_pushed_commit(self):
        before = git(self.origin, "rev-parse", "HEAD")
        self.commit("src/b.py", f'KEY = "{FAKE_KEY}"\n', "erster")
        self.commit("src/c.py", "y = 2\n", "zweiter")
        done, read = self.push(self.checkout(), before, INPUT_FAIL_ON_FINDINGS="true")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("src/b.py:1", read("summary.md"))

    def test_first_push_of_a_branch_is_compared_with_the_default_branch(self):
        self.commit("src/b.py", f'KEY = "{FAKE_KEY}"\n', "erster")
        self.commit("src/c.py", "y = 2\n", "zweiter")
        done, read = self.push(self.checkout(), "0" * 40, INPUT_FAIL_ON_FINDINGS="true")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("origin/main...HEAD", read("summary.md"))

    def test_push_without_known_previous_state_is_not_checked(self):
        self.commit("src/b.py", "y = 2\n")
        repo = self.checkout()
        cases = {
            "Stand nach Force-Push weg": ("a" * 40, {}),
            "erster Push des Standard-Branches": ("0" * 40, {"GITHUB_REF_NAME": "main", "GITHUB_REF": "refs/heads/main"}),
            "Ereignis unlesbar": ("0" * 40, {"GITHUB_EVENT_PATH": str(self.tmp / "fehlt.json")}),
            "kein SHA": ("--output=x", {}),
        }
        for name, (before, env) in cases.items():
            with self.subTest(name):
                done, read = self.push(repo, before, **env)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertEqual(read("reviews.json"), "")

    # --- Pull Request: der Maßstab kommt aus dem Ziel-Branch ---

    def on_main(self, path: str, text: str) -> None:
        git(self.origin, "checkout", "-q", "main")
        self.commit(path, text, "Maßstab")
        git(self.origin, "checkout", "-q", "-B", "feat")

    def test_pull_request_cannot_soften_its_own_spec(self):
        self.on_main("docs/spec.json", json.dumps(SPEC))
        softened = SPEC | {"acceptance_criteria": [SPEC["acceptance_criteria"][0] | {"critical": False}]}
        self.commit("docs/spec.json", json.dumps(softened))
        repo = self.checkout()
        for path in ("docs/spec.json", "./docs/spec.json", str(repo / "docs/spec.json")):
            with self.subTest(path):
                (self.tmp / "out" / "summary.md").unlink(missing_ok=True)
                done, read = self.run_action(repo, INPUT_SPEC_PATH=path, INPUT_FAIL_ON_FINDINGS="true",
                                             INPUT_BLOCK_ON_CRITICAL_CRITERIA="true")
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn("ändert die Datei", read("summary.md"))

    def test_pull_request_cannot_delete_its_spec(self):
        self.on_main("spec.json", json.dumps(SPEC))
        git(self.origin, "rm", "-q", "spec.json")
        git(self.origin, "commit", "-q", "-m", "weg")
        done, _ = self.run_action(self.checkout(), INPUT_SPEC_PATH="spec.json", INPUT_FAIL_ON_FINDINGS="true",
                                  INPUT_BLOCK_ON_CRITICAL_CRITERIA="true")
        self.assertEqual(done.returncode, 1)

    def test_new_spec_is_used_and_named_as_new(self):
        self.commit("spec.json", json.dumps(SPEC))
        done, read = self.run_action(self.checkout(), INPUT_SPEC_PATH="spec.json")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("0 von 1", read("summary.md"))
        self.assertIn("nicht im Ziel-Branch", read("summary.md"))

    def test_pull_request_cannot_remove_architecture_rules(self):
        self.on_main("architecture.toml",
                     '[[rules]]\nrule_id = "no-os"\npath_patterns = ["src/**"]\nforbidden_imports = ["os"]\n')
        self.commit("architecture.toml", "# leer\n")
        self.commit("src/b.py", "import os\n")
        _, read = self.run_action(self.checkout(), INPUT_ARCHITECTURE_PATH="architecture.toml")
        self.assertEqual([f["category"] for f in json.loads(read("report.json"))["findings"]], ["architecture"])

    def test_starts_without_the_contracts_package(self):
        """Fremde Repositories haben sdlc-contracts nicht installiert."""
        code = ("import sys; sys.modules['sdlc_contracts'] = None; "
                "import pruefstand.action_runner; from pathlib import Path; from pruefstand.spec import load_spec\n"
                "try: load_spec(Path('spec.md'))\n"
                "except ValueError as exc: print(exc)")
        self.commit("spec.md", "---\nformat: factory-spec/v1\n---\n")
        done = subprocess.run([sys.executable, "-c", code], cwd=self.origin, capture_output=True, text=True,
                              env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("sdlc-contracts", done.stdout)


if __name__ == "__main__":
    unittest.main()
