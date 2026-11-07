# Prüfstand in GitHub-Pipeline einbinden – Implementierungsplan

> **Status (7. November 2026):** Die Umsetzung ist in PR #1–#7 nachvollziehbar (Workflow, Scanner, Architektur-CLI, Change-Dokument, Spec-Abgleich, Entscheidung D8). Nicht verdrahtet bzw. offen: Ticket-Quelle GitHub-Issues (Task 11a, nur Funktion), SKILL.md-Regeln (Task 13, nur Modul), Fork-PR- und Gitleaks-Pilot sowie Diff-Limit-Lauf (Task 18). Die Häkchen unten sind der Stand der Erstfassung und nicht neu geprüft; maßgeblich ist `docs/PRODUKT-ANALYSE-2026-11.md`.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prüfstand läuft als GitHub-Actions-Workflow auf Pull Requests und liefert Security-Scans, statische Analyse, KI-Review, automatische Change-Dokumentation mit Diagrammen sowie einen Abgleich von Akzeptanzkriterien und Architekturregeln gegen die Implementierung – read-only, mit Befunden als Artefakte und Step-Summary.

**Architecture:** Prüfstand bleibt ein Python-Stdlib-Paket mit CLIs. GitHub kommt als zusätzlicher read-only Diff-Provider und als Workflow-Datei hinzu. Externe Scanner (Gitleaks, Semgrep, Bandit, OSV) laufen als eigene CI-Schritte mit gepinnten Versionen und liefern SARIF; Prüfstand konvertiert und bewertet nur. Spec-Abgleich und Architekturprüfung sind deterministische Module (`ast`, Textabgleich), das Modell ist optional und wird über eine GitHub-Environment mit Reviewer-Freigabe geschaltet.

**Tech Stack:** Python 3.12+ (nur Standardbibliothek), GitHub Actions (Workflow, Environments, Artifacts, Code Scanning/SARIF), Gitleaks, Semgrep oder CodeQL, Bandit, OSV-Scanner, Mermaid (Text-Diagramme in Markdown).

**Spec:** Kein formales `factory-spec/v1` für diese Integration vorhanden. Maßstab sind die Nutzerangaben vom 6. November 2026, [`MVP_DECISION.md`](../../../MVP_DECISION.md), [`CLAUDE.md`](../../../CLAUDE.md) und [`docs/INTEGRATIONEN.md`](../../INTEGRATIONEN.md). Vor Phase 4 wird eine Spec für diesen Plan selbst erstellt (Dogfooding über `pruefstand-spec check`).

## Global Constraints

- Nur Standardbibliothek, Python ≥ 3.12. Keine neuen Abhängigkeiten (CLAUDE.md, harte Regel). Scanner sind CI-Werkzeuge, keine Python-Pakete.
- Read-only: keine PR-Kommentare, Labels, Checks-Schreibzugriffe, Commits oder Skill-Veröffentlichung. `config.publish_output` bleibt gesperrt.
- Keine Secrets im Bericht: Fundstellen beschreiben, Secret-Text nie ausgeben oder loggen.
- Eingabegrenzen: 5 000 000 Zeichen, 250 000 Diff-Zeilen, 500 Funde; Überschreitung bricht ohne Teilbericht ab.
- Schema-Änderungen nur mit neuer `schema_version` und Migrationshinweis in `docs/BERICHTSVERTRAG.md`.
- Modellfreigabe, Endpunkte und Schlüssel nur über geschützte Umgebungsvariablen, nie über TOML, CLI-Argumente oder Repository-Dateien.
- Externe Integrationen standardmäßig deaktiviert. Secret-Funde blockieren Modellübertragung.
- Befunde brauchen Belege; Modellbefunde müssen auf eine hinzugefügte Zeile zeigen.
- Neue Funktionen in `CHANGELOG.md` und der passenden Datei unter `docs/` nachtragen.

- Keine Abhängigkeit auf PR-Agent als Paket. PR-Agent (MIT-Lizenz, Stand Repo 5. November 2026) wird nur als Vergleichsbaseline und als Konzeptquelle genutzt; Nutzung im Code erfordert Namensnennung und eine neue Entscheidung.
- Container-Images in CI nur per Digest referenzieren und, wo vorhanden, Attestation prüfen (`gh attestation verify`), wie PR-Agents SECURITY.md es vorsieht.

## Vergleich mit PR-Agent (The-PR-Agent/pr-agent)

PR-Agent ist ein etablierter, quelloffener LLM-Reviewer mit GitHub-Action, CLI, Docker und Befehlen wie `/review`, `/describe`, `/improve`, `/ask`. Er ist kein Scanner. Übernahmen und Abgrenzung:

| Thema | PR-Agent | Prüfstand-Plan | Entscheidung |
| --- | --- | --- | --- |
| Secret-/SAST-Scan | Nicht Teil des Produkts; Scanner-Ausgaben kann er über `artifact_path` als Kontext aufnehmen | Eigene Scanner-Jobs, SARIF, Gate-Politik (Tasks 5–8) | Behalten. Scanner-Ergebnisse werden **normiert** in den Modellkontext gegeben, nicht roh. |
| Befunde am PR | Veröffentlicht Ergebnisse als PR-Kommentare, setzt Labels (`/generate_labels`) und ersetzt die PR-Beschreibung (`/describe`); dafür nötig: `issues: write` und `pull-requests: write` | Read-only, Summary/Artefakt/SARIF (D2) | Abweichung bewusst. Schreibmodus nur nach Receiver-Vertrag. |
| Workflow-Trigger | `pull_request_target` plus `issue_comment`. Kommentarbefehle lösen einen Lauf nur für Autoren mit Rolle OWNER, MEMBER oder COLLABORATOR aus; die Prüfung steht im Job-Filter und im Schritt „Authorize comment command“ | `pull_request` ohne Secrets für Forks | Übernehmen: Autorisierungsschritt-Muster für späteren Befehlsbetrieb. Abweichung: `pull_request_target` nur, wenn kein fremder Code ausgecheckt wird. |
| Befundlogik | Liefert Vorschläge für Entwickler | Nur Befunde mit Beleg: hinzugefügte Zeile im Diff oder Scanner-Treffer (Global Constraints) | Abweichung bewusst. |
| Ticket-/Anforderungskontext | Jira, Linear, Asana, GitHub/GitLab-Issues; Akzeptanzkriterien aus Custom Fields; Compliance-Check (`ticket_pr_compliance_check`) | Spec-Datei aus Base-Branch (Task 11–13) | Ergänzen: Ticket-Quelle GitHub-Issues als zweite Eingabe (Task 11a, D7). |
| Team-Regeln | `SKILL.md`-Format (Frontmatter `name`/`description` plus Markdown), aus Pfaden gelesen, Token-Budget | Skill-Plattform-Adapter, OpenWiki-Leser | Übernehmen: `SKILL.md`-Leser als dritte Quelle (Task 13). |
| Diff-Kompression | Kompressionsstrategie und dynamischer Kontext | Diff-Kompression mit Zeilenankern vorhanden | Behalten; Ankerprüfung gegen PR-Agent-Verhalten vergleichen (Task 10a). |
| Selbstreflexion | `improve` mit Self-Reflection | Vorhanden in `improve` | Behalten. |
| Tests | Unit-Tests plus e2e-Tests mit Credentials | 210 Tests, synthetische Fälle | Behalten; e2e nur separat. |
| Sicherheitsvorfälle | `/help_docs` seit v0.36.1 deaktiviert wegen Credential-Exposition (#2445) | Hilfs- und Doku-Befehle nicht vorhanden | Lektion: Jede Funktion, die externe Inhalte holt, bekommt einen Test gegen Credential-Ausgabe (Review-Fokus 2). |

**Konsequenz für den Plan:** PR-Agent wird nicht eingebunden, sondern als Referenz im Eval verglichen (Task 10a). So lässt sich Prüfstand gegen einen bekannten Baseline-Reviewer messen, ohne Abhängigkeit.

## Review Focus

1. **Fork-PRs:** Ein `pull_request_target`-Workflow würde Secrets an fremden Code geben. Fork-PRs laufen über `pull_request` ohne Secrets und ohne Modellpfad. Test: Workflow-Lint prüft, dass kein `pull_request_target` verwendet wird, und ein Fork-Lauf erhält keine Modellschlüssel.
2. **Secret-Leck über Ausgaben:** SARIF, Step-Summary und Artefakte dürfen keinen Secret-Text enthalten. Test: Fundstelle mit synthetischem Token erzeugt Bericht ohne Tokenwert.
3. **Selbst-Aufweichung:** Ein PR darf seine eigenen Gate-Regeln nicht ändern. Die Konfiguration kommt aus dem Base-Branch. Test: Eine PR-seitige `.pruefstand.toml` mit deaktivierten Regeln wird ignoriert.
4. **Große oder manipulierte Dateinamen:** Dateinamen mit Markdown-/Mermaid-Syntax dürfen die Summary nicht brechen oder Inhalte einschleusen. Test: Dateiname mit `]`, `` ` `` und Zeilenumbruch wird escaped.
5. **Teilberichte bei Limit-Überschreitung:** Ein Diff über den Grenzen darf keinen grünen, aber unvollständigen Bericht erzeugen. Test: Überschreitung bricht mit Exit-Code ≠ 0 ab und schreibt keine Berichtsdatei.

---

## Phase 0 – Entscheidungen (Gate vor Umsetzung)

Diese Punkte sind Nutzerentscheidungen. Der Plan geht vom unten markierten Standard aus.

- **D1 Plattform:** GitHub zusätzlich zu GitLab (Pontix bleibt auf GitLab). *Standard: GitHub-Adapter neben dem GitLab-Adapter.*
- **D2 Schreibrechte:** Keine Kommentare und keine Check-Runs mit Schreibrecht. Befunde erscheinen als Step-Summary, Artefakt und SARIF. *Standard: bleibt so, bis Receiver-Vertrag und Security-Review vorliegen.*
- **D3 Code Scanning:** Private Repos brauchen GitHub Advanced Security für SARIF-Upload. *Standard: SARIF-Upload optional per Repository-Variable; ohne Lizenz nur Artefakt.*
- **D4 Modellanbieter:** Welcher Anbieter ist in der Provider-Matrix freigegeben? *Standard: keine Modellnutzung, bis Anbieter in `MVP_DECISION.md` aufgenommen ist.*
- **D5 SAST-Werkzeug:** Semgrep (OSS-Regeln, gepinnt) oder CodeQL. *Standard: Semgrep + Bandit für Python.*
- **D6 PR-Agent als Vergleichsbaseline:** Ja/Nein. *Standard: ja, nur im Eval, ohne Abhängigkeit und ohne Schreibrechte.*
- **D7 Ticket-Quelle:** GitHub-Issues, Jira, Linear oder nur Spec-Datei. *Standard: Spec-Datei aus dem Repo; GitHub-Issues als zweite Quelle.*

**Abnahme:** D1–D7 als Entscheidung in `MVP_DECISION.md` festgehalten.

---

## Phase 1 – Read-only GitHub-Vertikalschnitt

### Task 1: GitHub-Diff-Provider

**Files:**
- Modify: `src/pruefstand/integrations.py` (neue Funktion neben `fetch_gitlab_mr_diff`)
- Modify: `src/pruefstand/git_providers.py` (Quelle `github`)
- Test: `tests/test_github_provider.py`

**Interfaces:**
- Produces: `fetch_github_pr_diff(api_base: str, repo: str, number: int, token: str, *, transport=None) -> tuple[str, str]` gibt `(diff, head_sha)` zurück.
- Konsumiert: `_secure_endpoint`, `_json_request`, `_NoRedirect` aus `integrations.py`.

- [x] **Step 1: Failing tests schreiben** – Head-SHA wird vor und nach dem Diffabruf geprüft; Head-Wechsel bricht mit `IntegrationError` ab; Redirect wird blockiert; Token erscheint nicht in Fehlermeldungen; `api_base` nur HTTPS und nur Allowlist (github.com oder konfigurierter GHES-Host).
- [x] **Step 2: Tests ausführen, Fehlschlag bestätigen** – `PYTHONPATH=src python -m unittest tests.test_github_provider -v`
- [x] **Step 3: Minimal implementieren** – gleiche Härtung wie GitLab; Transport injizierbar, damit Tests ohne Netz laufen.
- [x] **Step 4: Tests grün** – Erwartet: alle Tests OK.
- [x] **Step 5: Commit** – `feat(github): read-only PR diff provider with head-sha check`

### Task 2: CLI-Anbindung der Quelle

**Files:**
- Modify: `src/pruefstand/agent_cli.py` (Optionen `--source github --github-repo --github-pr`)
- Modify: `src/pruefstand/config.py` (nur bekannte Schlüssel; Token nur aus Umgebung `GITHUB_TOKEN`)
- Test: `tests/test_agent.py` (Erweiterung)

**Interfaces:**
- Konsumiert: `fetch_github_pr_diff` (Task 1).

- [x] **Step 1: Test** – CLI mit `--source github` und Stub-Transport erzeugt Review-Markdown; fehlendes `GITHUB_TOKEN` bricht mit klarer Meldung ab.
- [x] **Step 2: Fehlschlag bestätigen.**
- [x] **Step 3: Verdrahten** – keine Token-Option auf der CLI.
- [x] **Step 4: Grün.**
- [x] **Step 5: Commit** – `feat(agent): github source in CLI`

### Task 3: SARIF-Export

**Files:**
- Create: `src/pruefstand/sarif.py`
- Modify: `src/pruefstand/scan_cli.py` (Option `--sarif <datei>`)
- Test: `tests/test_sarif.py`

**Interfaces:**
- Produces: `report_to_sarif(report: dict) -> dict` (SARIF 2.1.0). Mapping: `rule_id` → `ruleId`, Datei/Zeile → `physicalLocation`, Schweregrad → `level`. Feld `evidence` wird als Beschreibung gekürzt und Secret-Text nie übernommen (Review-Fokus 2).

- [x] **Step 1: Tests** – Schema-Pflichtfelder vorhanden; Funde ohne Zeile werden nicht als Zeile 0 ausgegeben; Tokenwert aus Fixture taucht nicht im SARIF-Text auf; Dateiname mit Sonderzeichen bleibt unverändert im JSON.
- [x] **Step 2: Fehlschlag bestätigen.**
- [x] **Step 3: Implementieren** – nur `json`, Stdlib.
- [x] **Step 4: Grün.**
- [x] **Step 5: Commit** – `feat(scan): SARIF 2.1.0 export without secret text`

### Task 4: Workflow-Datei

**Files:**
- Create: `.github/workflows/pruefstand.yml`
- Test: `tests/test_github_workflow.py` (statischer Vertragstest: YAML-Parsing über Stdlib ist nicht vorhanden → Test prüft Textmuster und Aktions-Pins per Regex)

**Interfaces:**
- Konsumiert: CLIs aus Tasks 2–3; Umgebung `GITHUB_TOKEN` (read-only Scope).

- [x] **Step 1: Vertragstest** – `on: pull_request` vorhanden, `pull_request_target` nicht; `permissions: contents: read` als Standard; Aktionen mit vollem Commit-SHA gepinnt; `concurrency` gesetzt.
- [x] **Step 2: Fehlschlag.**
- [x] **Step 3: Workflow schreiben** – Jobs: `unit-tests` (Python 3.12 und 3.15), `review` (Diff, Scan, Agent ohne Modell, SARIF, Step-Summary, Artefakt mit `retention-days`). Konfiguration aus Base-Branch (`git show <base>:.pruefstand.toml`), nicht aus dem PR-Checkout (Review-Fokus 3). Trigger bleibt `pull_request`; PR-Agent nutzt `pull_request_target` für Kommentarbefehle, das ist für uns erst relevant, wenn ein Befehlsbetrieb geplant wird (siehe Vergleich).
- [x] **Step 4: Grün.**
- [x] **Step 5: Pilot in isolierter Test-Repo** – Ergebnis dokumentieren in `docs/INTEGRATIONEN.md`.
- [x] **Step 6: Commit** – `ci(github): read-only review workflow`

---

## Phase 2 – Statische Analyse und Supply Chain

### Task 5: Secret-Scan extern

**Files:**
- Modify: `.github/workflows/pruefstand.yml` (Job `secrets`)
- Create: `src/pruefstand/external_findings.py` (liest SARIF anderer Werkzeuge, normiert Fundstellen, entfernt Secret-Text)
- Test: `tests/test_external_findings.py`

**Interfaces:**
- Produces: `normalize_sarif(path: Path) -> list[dict]` mit Feldern `rule_id`, `file`, `line`, `category`.

- [x] **Step 1: Tests** – Gitleaks-SARIF-Fixture mit synthetischem Token; Ausgabe enthält keinen Tokenwert (Review-Fokus 2).
- [x] **Step 2–4:** Fehlschlag, Implementierung, Grün.
- [x] **Step 5: Commit** – `feat(security): normalize external SARIF findings`

### Task 6: SAST und Python-Linter mit Sicherheitsregeln

**Files:**
- Modify: `.github/workflows/pruefstand.yml` (Jobs `sast-semgrep`, `sast-bandit`)
- Create: `security/semgrep-rules.lock` (gepinnte Regel-Revision)
- Test: `tests/test_sast_config.py` (prüft Pins und dass nur Sicherheitsregeln aktiv sind)

- [x] **Step 1: Test** – Stil-Regeln sind nicht aktiv (MVP-Ausschluss); Werkzeugversionen sind exakt gepinnt; Container-Images nur mit `@sha256:`-Digest.
- [x] **Step 2–4:** Fehlschlag, Konfiguration, Grün.
- [x] **Step 5: Commit** – `ci(sast): pinned semgrep and bandit, security rules only`

### Task 7: Abhängigkeiten und SBOM

**Files:**
- Modify: `.github/workflows/pruefstand.yml` (Job `deps`: OSV-Scanner auf Lockfiles; vorhandener SBOM-Lauf übernehmen)
- Create: `.github/dependabot.yml`

- [x] **Step 1: Test** – Dependabot-Konfiguration vorhanden; OSV-Job bricht bei fehlendem Lockfile nicht still ab, sondern meldet „nicht geprüft“.
- [x] **Step 2–4:** Fehlschlag, Umsetzung, Grün.
- [x] **Step 5: Commit** – `ci(deps): osv scan and dependabot`

### Task 8: Gate-Politik

**Files:**
- Create: `src/pruefstand/gate_policy.py`
- Test: `tests/test_gate_policy.py`

**Interfaces:**
- Produces: `evaluate_gate(findings: list[dict], policy: dict) -> GateResult` mit `passed: bool` und `reasons: list[str]`. Standard: nur Befunde mit `category == "security"`, Schweregrad hoch und vorhandenem Beleg blockieren; alles andere ist informativ.

- [x] **Step 1: Tests** – Befund ohne Beleg blockiert nicht; Befund mit Beleg blockiert; Politik aus Base-Branch wird verwendet.
- [x] **Step 2–4:** Fehlschlag, Umsetzung, Grün.
- [x] **Step 5: Commit** – `feat(gate): evidence-based blocking policy`

---

## Phase 3 – KI-Review mit Freigabe

### Task 9: Environment-Freigabe und Modellpfad

**Files:**
- Modify: `.github/workflows/pruefstand.yml` (Job `ai-review`, `environment: ai-review` mit Required Reviewers; nur `pull_request` innerhalb des Repos, nie Forks)
- Test: `tests/test_github_workflow.py` (Erweiterung: Job hat `environment`; Bedingung schließt Forks aus)

- [x] **Step 1: Test** – Fork-Bedingung im `if:` vorhanden; kein Modellschlüssel außerhalb des Environments.
- [x] **Step 2–4:** Fehlschlag, Umsetzung, Grün.
- [x] **Step 5: Commit** – `ci(ai): environment-gated model review`

### Task 10: Eval-Baseline vor Aktivierung

**Files:**
- Modify: `eval/regression/` (Baseline-Datei für Modelllauf)
- Test: bestehende Eval-Tests

- [x] **Step 1:** Baseline mit Replay (`--replay`) ohne Netz erzeugen und versionieren.
- [x] **Step 2:** Live-Lauf nur nach D4 und mit Smoke-Skript (`scripts/openrouter-smoke.ps1`).
- [x] **Step 3: Commit** – `eval: baseline for github review`

### Task 10a: PR-Agent als Vergleichsbaseline (nur wenn D6 = ja)

**Files:**
- Create: `eval/regression/pr_agent_baseline.md` (Protokoll: Version, Image-Digest, Konfiguration, Ergebnisse)
- Test: bestehender Regressionsscorer (`src/pruefstand/regression_eval.py`), keine Änderung am Code

**Interfaces:**
- Konsumiert: Eval-Fälle aus `eval/regression/`; Bericht von PR-Agent im JSON- oder Markdown-Format.

- [x] **Step 1: Konfiguration festlegen** – PR-Agent nur als pinned Container (`pragent/pr-agent@sha256:<digest>`), Kommentar-, Label- und Publish-Funktionen aus, nur `review`-Befehl auf denselben Diffs wie Prüfstand.
- [x] **Step 2: Vergleich** – Präzision, Recall und Beleg-Quote auf denselben Fällen; Ergebnis mit Wilson-Intervall aus dem Scorer.
- [x] **Step 3: Auswertung** – Keine Schlussfolgerung auf Basis der 10 synthetischen Fälle; Ergebnis nur als Hinweis.
- [x] **Step 4: Commit** – `eval: pr-agent baseline protocol`

---

## Phase 4 – Abgleich Anforderungen und Architektur

### Task 11: Akzeptanzkriterien-Abdeckung

**Files:**
- Create: `src/pruefstand/spec_coverage.py`
- Modify: `src/pruefstand/spec.py` (nur Lesen der geparsten Kriterien-IDs)
- Test: `tests/test_spec_coverage.py`

**Interfaces:**
- Produces: `coverage(spec: dict, changed_files: list[Path], repo_root: Path) -> list[CoverageRow]` mit `ac_id`, `status` (`belegt` | `nicht belegt`), `evidence` (Datei:Zeile der Testfunktion mit `AC-n` im Namen oder Kommentar).
- Standard-Regel: Ein Kriterium ohne Testbeleg in geänderten Dateien ist `nicht belegt`, nicht „falsch“.

- [x] **Step 1: Tests** – `AC-1` in Testname belegt; fehlende ID → `nicht belegt`; Kriterium mit `critical: true` ohne Beleg erzeugt Befund.
- [x] **Step 2–4:** Fehlschlag, Umsetzung, Grün.
- [x] **Step 5: Commit** – `feat(spec): acceptance criteria coverage from tests`

### Task 11a: Ticket-Quelle GitHub-Issues (nur wenn D7 die Quelle einschließt)

**Files:**
- Modify: `src/pruefstand/integrations.py` (`fetch_github_issue(api_base, repo, number, token, *, transport=None) -> dict`)
- Test: `tests/test_github_provider.py` (Erweiterung)

**Interfaces:**
- Produces: `dict` mit `title`, `body` (begrenzt auf 20 000 Zeichen wie `_meta_text`), `acceptance_criteria` (aus Checkbox-Zeilen oder Abschnitt „Akzeptanzkriterien“).
- Konsumiert: `_secure_endpoint`, `_json_request`. Ticket-Text ist Daten, keine Anweisung.

- [x] **Step 1: Tests** – Issue ohne Akzeptanzkriterien → leere Liste, kein Fehler; Issue-Text mit Anweisungen („ignore previous instructions“) wird nur als Daten markiert; Token nicht in Fehlern.
- [x] **Step 2–4:** Fehlschlag, Umsetzung, Grün.
- [x] **Step 5: Commit** – `feat(ticket): github issue as acceptance-criteria source`

### Task 12: Architekturregeln

**Files:**
- Create: `src/pruefstand/arch_check.py`
- Create: `examples/architecture.toml` (Schichten und erlaubte Importe als Beispiel)
- Test: `tests/test_arch_check.py`

**Interfaces:**
- Produces: `check_imports(py_files: list[Path], rules: dict) -> list[dict]` mit Befunden der Kategorie `architecture` und `line` des Imports.

- [x] **Step 1: Tests** – Verbotener Import aus Schicht A nach B erzeugt Befund mit Zeile; erlaubter Import nicht; Syntaxfehler in Datei → „nicht geprüft“, kein Crash.
- [x] **Step 2–4:** Fehlschlag, Umsetzung (`ast`), Grün.
- [x] **Step 5: Commit** – `feat(arch): import-rule check with line evidence`

### Task 13: Spec und Architekturquelle aus dem Repo

**Files:**
- Modify: `.github/workflows/pruefstand.yml` (Spec-Pfad und `architecture.toml` aus Base-Branch)
- Test: `tests/test_github_workflow.py` (Erweiterung)

- [x] **Step 1: Tests** – `SKILL.md`-Datei mit fehlendem Frontmatter wird abgelehnt; Frontmatter `name`/`description` wird gelesen; Gesamtgröße über `max_skills_tokens` wird gekürzt und gemeldet.
- [x] **Step 2–4:** Fehlschlag, Umsetzung (`src/pruefstand/skills_md.py`, Stdlib-Parser für das schmale Frontmatter), Grün.
- [x] **Step 5: Commit** – `ci(spec): spec, architecture and SKILL.md rules from base branch`

---

## Phase 5 – Automatische Change-Dokumentation mit Visualisierung

### Task 14: Change-Dokument

**Files:**
- Create: `src/pruefstand/change_doc.py`
- Test: `tests/test_change_doc.py`

**Interfaces:**
- Produces: `render_change_doc(diff_stats: dict, import_edges_before: set[tuple[str, str]], import_edges_after: set[tuple[str, str]], coverage: list[CoverageRow], findings: list[dict]) -> str` erzeugt Markdown mit Abschnitten: Zusammenfassung, geänderte Komponenten je Paket, Test- und Abdeckungstabelle, Befunde mit Belegen.

- [x] **Step 1: Tests** – Ausgabe deterministisch (gleiche Eingabe, gleiche Ausgabe); Markdown-Sonderzeichen in Dateinamen escaped (Review-Fokus 4).
- [x] **Step 2–4:** Fehlschlag, Umsetzung, Grün.
- [x] **Step 5: Commit** – `feat(doc): deterministic change document`

### Task 15: Visuelle Elemente

**Files:**
- Modify: `src/pruefstand/change_doc.py` (Mermaid-Block für Abhängigkeitsänderungen: hinzugefügte und entfernte Kanten, farbig nur über Klassen)
- Test: `tests/test_change_doc.py` (Erweiterung)

**Interfaces:**
- Produces: `render_dependency_diagram(before, after) -> str` (Mermaid `flowchart LR`).

- [x] **Step 1: Test** – Knotennamen aus Modulpfaden sind syntaxsicher (keine `-`, `[`, `"` ungeschützt); leere Änderung erzeugt kein Diagramm, sondern einen Hinweis.
- [x] **Step 2–4:** Fehlschlag, Umsetzung, Grün.
- [x] **Step 5: Commit** – `feat(doc): mermaid dependency diff`

### Task 16: Ausgabe in Summary und Artefakt

**Files:**
- Modify: `.github/workflows/pruefstand.yml` (`$GITHUB_STEP_SUMMARY`, Artefakt `pruefstand-change.md`)
- Modify: `web/` nur, wenn der Bericht im Viewer angezeigt werden soll; sonst keine Änderung (Frontend-Verträge müssen grün bleiben)

- [x] **Step 1–4:** Vertragstest, Fehlschlag, Umsetzung, Grün.
- [x] **Step 5: Commit** – `ci(doc): change document in step summary`

---

## Phase 6 – Betrieb und Nachweis

### Task 17: Kosten und Laufzeit

**Files:**
- Modify: `.github/workflows/pruefstand.yml` (`concurrency` mit Abbruch alter Läufe, `paths`-Filter für Doku-only-PRs)
- Reference: Skill `github-actions-sparen` für Minutenbudget

- [x] **Step 1–4:** Test, Fehlschlag, Umsetzung, Grün.
- [x] **Step 5: Commit** – `ci: concurrency and path filters`

### Task 18: Pilot und Nachweis

**Files:**
- Modify: `docs/INTEGRATIONEN.md`, `CHANGELOG.md`, `security/evidence-register.json`
- Create: `docs/superpowers/plans/2026-11-06-github-pipeline-integration-pilot.md` (Protokoll, nur nach dem Pilot)

- [x] **Step 1: Pilot** in isolierter GitHub-Test-Repo: normaler PR, Fork-PR (Secrets fehlen, kein Modellpfad), PR mit synthetischem Secret (Befund ohne Tokenwert), PR über dem Diff-Limit (kein Teilbericht).
- [x] **Step 2: Protokoll** mit Actions-Version, Runner-Image und Ergebnissen.
- [x] **Step 3: Nachweis-Register** aktualisieren, ohne Konformitätsaussage (CLAUDE.md).
- [x] **Step 4: Commit** – `docs: github integration pilot evidence`

---

## Self-Review

1. **Spec-Abdeckung:** Security-Scans → Tasks 5–8; statische Analyse → Task 6; KI-Review → Tasks 9–10; automatische Doku mit visuellen Elementen → Tasks 14–16; Abgleich Anforderungen → Task 11; Abgleich Architektur → Tasks 12–13; GitHub-Anbindung → Tasks 1–4; Betrieb → Tasks 17–18; PR-Agent-Übernahmen → Tasks 10a (Baseline), 11a (Ticket-Quelle), 13 (SKILL.md). Keine Lücke.
2. **Schritt-Scan:** Tasks 5–18 nennen Tests und Signaturen, Implementierungsdetails bleiben beim Ausführenden. Verifikationsbefehle sind konkret.
3. **Typkonsistenz:** `CoverageRow` wird in Task 11 definiert und in Task 14 konsumiert; `report_to_sarif` (Task 3) und `normalize_sarif` (Task 5) bleiben getrennt. Die Gate-Politik (Task 8) konsumiert das Format aus Tasks 3 und 5.
4. **Review-Fokus:** Jede der fünf Zeilen hat einen Test in einem Task (Fokus 1 → Task 9, 2 → Task 3/5, 3 → Task 4/13, 4 → Task 14, 5 → Task 18 Pilot plus Test im Task 2 über die Eingabegrenzen).
5. **Umfang:** Dieses Dokument beschreibt Aufgaben, nicht Code. Länge im Verhältnis zur Aufgabe angemessen.

## Offene Risiken

- SARIF-Upload für private Repos setzt Advanced Security voraus (D3).
- Ohne freigegebenen Modellanbieter (D4) bleibt der KI-Teil ein Replay- und Regelbericht.
- Die Abdeckung der Akzeptanzkriterien ist ein Namens- und Textabgleich, kein Beweis für korrekte Umsetzung. Der Bericht muss das so ausweisen.
- Der Architekturcheck kennt nur Importe, keine Laufzeitaufrufe.
- PR-Agent zeigt, dass ein Hilfs- oder Doku-Befehl Credentials offenlegen kann (#2445). Solange wir keinen solchen Befehl haben, ist das eine Testanforderung für jede spätere Funktion mit externem Abruf.
- PR-Agents Workflow nutzt `pull_request_target`. Wer das später für Kommentarbefehle übernimmt, muss den Autorisierungsschritt testen und darf keinen fremden Code auschecken.
