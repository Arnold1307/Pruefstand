# Changelog

Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/). Versionen
folgen dem Prototyp-Stand in `pyproject.toml`.

## [Unreleased]

### Fixed
- **SARIF-Anzeige:** Wenn der Import keine Einschätzung enthält, zeigt der Viewer „nicht angegeben“ statt eines erfundenen Prozentwerts.
- **Grünes Gate ohne Prüfung:** Bei flachem Checkout (Standard von `actions/checkout`) fehlte der Diff, und die Action meldete „Gate Passed“ mit 0 Befunden. Jetzt Exit 2, `gate-passed=false` und ein Hinweis auf `fetch-depth: 0`.
- **Action startete nur in der eigenen CI:** Das Paket `sdlc-contracts` war Pflicht beim Start. Es wird nur noch für Markdown-Specs geladen und von der Action selbst bereitgestellt. Die CI installiert es für den Selbsttest nicht mehr vorab.
- Die Befehle `review`, `describe`, `improve` und `compliance` liefen in der Action nie (`TypeError`, nur in einem HTML-Kommentar sichtbar).
- Eine Spec oder Produktivcode mit der Kriterien-ID galt als Testbeleg. Es zählen nur noch Testdateien; `SPEC-5#AK-1` belegt nicht mehr `SPEC-21`.
- Architektur- und Kriterien-Befunde fehlten `id`, `status` und `confidence`; der Bericht verletzte den eigenen Vertrag. Die Action prüft ihn nun vor dem Schreiben.
- Nicht lesbare Spec oder Architekturregeln standen nur im Log. Sie verhindern jetzt das Bestehen des Gates.
- Die Action lief bei einem Fehler ein zweites Mal und schrieb die Zusammenfassung doppelt.
- Das Änderungsdokument der Action nannte nie geänderte Dateien. Fehlende Ausgabeordner werden angelegt.
- `evaluate_gate` lehnt unbekannte Schlüssel ab; die Action übergab bisher falsche Namen, die wirkungslos blieben.
- Bei `push` prüfte die Action nur den letzten Commit. Ein Secret in einem früheren Commit desselben Pushs blieb unentdeckt. Jetzt zählt der Stand vor dem Push; ist er unbekannt, gilt die Änderung als nicht geprüft.
- Ein Pull Request konnte Spec und Architekturregeln ändern, an denen er gemessen wird. Es gilt jetzt die Fassung im Ziel-Branch.

### Removed
- Action-Eingabe `github-token`: Sie hatte keine Wirkung.

### Added
- Der Viewer unterscheidet leere Filterergebnisse von Berichten ohne offene Befunde und bietet das Zurücksetzen der Filter an.
- `pruefstand-release-evidence` und Action-Eingabe `reviews-output`: Review-Einträge für `releaseproof release --reviews`.
- Testsuche im ganzen Repository und für gängige Sprachen statt nur `tests/*.py`.
- Action-Eingabe `block-on-critical-criteria` (Standard: aus).
- Zusammenfassung mit Urteil, Befunden und Umfang der Prüfung, einschließlich der nicht gelaufenen Prüfungen.


### Added
- Zugängliche Seitenhilfe im Offline-Review-Viewer: erklärt das lokale Öffnen von JSON-/SARIF-Berichten, Suche und Filter, Belege sowie Feedback-Export.

### Changed
- CI und Release prüfen gegen `sdlc-contracts` 2.2.0 (vorher 2.0.0) und installieren das neue Test-Extra `test` (`jsonschema`). Ohne beides konnte `tests/test_event_sender_schema.py` in der CI nicht laufen.
- CI und Release lesen das private Repo `sdlc-contracts` mit dem Repo-Secret `CONTRACTS_READ_TOKEN` (Fine-grained PAT, nur `Contents: Read` auf `sdlc-contracts`).
- Dokumentation an den Stand vom 6. Dezember 2026 angeglichen: Testzahl in `CLAUDE.md` und `README.md` auf 362 (Lauf grün). Die ACTOR-Aussage in `docs/INTEGRATIONEN.md` nennt jetzt den geprüften Empfänger `POST /api/v1/work/agent-handoff` (Code-Abgleich, kein Live-Test). `docs/PRODUKT-ANALYSE-2026-11.md` trägt einen Veraltungshinweis.

### Added
- Schematest der Ereignis-Sender (`tests/test_event_sender_schema.py`, WS-25 T6 / AK-3): `review.completed`, `review.started` und `review.failed` werden aus den echten Buildern gegen `sdlc-event-v1` und die Payload-Schemas aus `sdlc-contracts` geprüft. Ein unbekanntes Feld lässt den Test fehlschlagen und nennt Ereignistyp und Feld.
- Zustellung von `review.completed` mit Wiederholung und Spool (`pruefstand.events`, WS-25 T5): Jeder Versand hat bis zu drei Versuche (`DELIVERY_ATTEMPTS`, Abstand `RETRY_DELAY_SECONDS`). Ist ein Endpunkt konfiguriert und die drei Versuche scheitern, endet `pruefstand-handoff` mit Exit 2; ohne Endpunkt bleibt der Lauf wie bisher erfolgreich. Vor jedem Lauf stellt `flush_spool` die Dateien aus `out/events/` erneut zu und löscht zugestellte. Neues Feld `EventDelivery.configured`. Die Testsuite zählt 373 Tests (Lauf grün).
- company-brain Merge-Request-Review (`pruefstand.brain_review`, CLI `pruefstand-brain-review`): Sendet Diffs und MR-Metadaten fail-closed über HTTPS (HTTP nur Loopback) an `POST /api/reviews/merge-request` mit Header `X-Company-Brain-Token`, blockiert lokal bei leeren Diffs, > 200 000 Zeichen oder erkannten Secrets vor jedem HTTP-Aufruf, überführt Ablehnungen (`SPEC_CONFLICT`, `NO_MATCHING_KNOWLEDGE`, …) in gültige Schema-v2-Befunde und ist opt-in über `COMPANY_BRAIN_URL` + `COMPANY_BRAIN_TOKEN` in `integrated_cli` und `action_runner` verdrahtet.
- Die Python-Abhängigkeit akzeptiert jetzt `sdlc-contracts` 2.x. Das optionale `otel`-Extra kann zusammen mit dem lokalen Vertragspaket für den Golden-Path-Trace installiert werden.
- Verknüpfung des Ereignisses `review.completed` mit Aufgabe und Merge: `task_ref` kommt aus `--task-id`, `merge_commit` aus dem neuen Argument `--merge-commit` (7 bis 64 Kleinbuchstaben-Hex, von der CI gesetzt; nie aus git im Code abgeleitet). Beide Felder fehlen im Payload, wenn sie unbekannt sind. Im Handoff steht der Wert unter `source.merge_commit`; das Handoff-Schema (`sdlc-contracts/schemas/agent-handoff.schema.json`) erlaubt das Feld als optionale Ergänzung. Die `handoff_id` ändert sich nur, wenn ein Merge-Commit angegeben ist. Ohne `--merge-commit` ordnet der Nachweis die Prüfung keinem Merge zu.
- Ereignis `review.completed` (`pruefstand.events`, WS-06 T5): Nach jedem Review sendet `handoff_cli` das Ereignis im Umschlag sdlc-event/v1 an company-mcp (`POST /api/v1/events`). Payload: `project`, `commit_sha`, `rule_version`, `findings_total`, `findings_by_severity` (Zähler je Schwere: critical, high, medium, low, info), `report_sha256` sowie optional `task_ref` und `merge_commit`; Befundtexte sind nicht enthalten. Ist kein Empfänger konfiguriert oder schlägt der Versand fehl, wird das Ereignis nach `out/events/<event_id>.json` geschrieben; die Prüfung läuft weiter. Konfiguration über `PRUEFSTAND_EVENTS_URL`, `PRUEFSTAND_EVENTS_TOKEN`, `PRUEFSTAND_TENANT_ID` (siehe `docs/INTEGRATIONEN.md`). Testhinweis: Die Handoff-Tests arbeiten in einem temporären Verzeichnis und ohne Ereignis-Variablen; im Repo entsteht dabei kein `out/events`.
- Offline-Replay bekannter Diffs (`pruefstand-replay`, `pruefstand.replay`): synthetische Fälle unter `eval/replay/`, lokaler Secret-/Diff-Scan ohne Netzwerk und ohne Modell; `--engine agent` ohne Schlüssel endet mit Exit 2 und `provider_not_approved`.
- MVP-Vertragsangleichung (`MVP_DECISION.md`): Systemzugriff um GitHub-PRs (§2) und Runner-Sicherheitsanforderungen für GitHub Actions (§6) erweitert.
- Berichts-Präzisierung (`pruefstand.change_doc`): Hinweis im Change-Dokument ergänzt, dass „belegt“ ein Namens- und Textabgleich im Testcode ist und keinen semantischen Beweis darstellt.
- Wiederverwendbare GitHub Action & Marketplace Integration (`action.yml`, `pruefstand.action_runner`): Composite Action mit Branding (`shield`, `blue`), Ein-/Ausgängen, automatischer Step Summary, SARIF-Export und CLI-Einstiegspunkt `pruefstand-action`.
- GitHub CI/CD Pipeline (`.github/workflows/pruefstand.yml`): Read-Only PR Review, Concurrency-Abbruch, Pfadfilter für Doku-PRs, SARIF 2.1.0- und Change-Dokument-Artefakte.
- GitHub Provider (`pruefstand.integrations.GitHubProvider`): rein lesender Abruf von PRs und Diffs über die GitHub-REST-API mit Head-SHA-Validierung und Secret-Scrubbing.
- GitHub Issue Criteria Fetcher (`pruefstand.integrations.fetch_github_issue`): Extraktion von Akzeptanzkriterien aus Issue-Checklisten mit Prompt-Injection-Schutz (`is_data_only`).
- SARIF 2.1.0 Export (`pruefstand.sarif`): Konvertierung von Prüfstand-Befunden in standardisiertes SARIF 2.1.0.
- Externe Befunde & Gitleaks Normalisierung (`pruefstand.external_findings`): Bereinigung und Secret-Maskierung von SARIF-Befunden externer Scanner.
- Gate-Policy (`pruefstand.gate_policy`): Bewertung von Befunden und Blockieren bei kritischen Sicherheitsbefunden mit Beleg.
- Architekturcheck im Workflow (`pruefstand.arch_cli`): prüft geänderte Dateien gegen `architecture.toml` aus dem Base-Branch und liefert Import-Kanten vor und nach dem PR. Die Change-Dokumentation zeigt damit das Abhängigkeits-Diagramm; zuvor blieb es leer. Nicht lesbare Regeln brechen den Lauf ab; nicht parsebare Dateien stehen als „nicht geprüft“ im Bericht.
- Change-Dokument als getestetes Modul (`pruefstand.change_cli`) statt Inline-Python im Workflow. Zeigt echte Zeilenzahlen (+/-) und die Hinweise, wenn Architektur- oder Spec-Abgleich nicht laufen.
- Spec-Abgleich in CI liest `factory-spec.md` (SpecLab-Export, D7) vor `factory-spec.json` aus dem Base-Branch.
- Sicherheit: Der Workflow hat keine Pfadfilter mehr. Vorher übersprangen Doku-only-PRs den gesamten Secret-Scan.
- Pilotprotokoll korrigiert: Nur tatsächlich gelaufene Szenarien sind als Ergebnis ausgewiesen (`docs/superpowers/plans/2026-11-06-github-pipeline-integration-pilot.md`).
- Architekturregeln kommen nur aus dem Base-Branch (`architecture.toml`). Die Beispieldatei fällt nicht mehr als Ersatz ein; Prüfstands eigene Regeln liegen jetzt in `architecture.toml` im Repo-Root.
- Akzeptanzkriterien werden repo-weit gesucht (Tests des Checkouts). Ein Beleg in einem unveränderten Test steht als „bestehender Test, nicht im PR geändert“ im Bericht; Belege aus dem PR haben Vorrang.
- Entscheidung D8 (`MVP_DECISION.md`): Die CI-Schranke blockiert bei Secret- und SAST-Befunden mit Beleg; Produkt-Merge-Sperre bleibt aus.
- Dokumentation auf den Stand vom 7. November 2026 gebracht: Testzahlen, Pilot-Aussagen, Merge-Gate-Aussagen und Status des Umsetzungsplans.
- Produkt- und Spec-Analyse: `docs/PRODUKT-ANALYSE-2026-11.md`.
- AST-basierter Architektur-Check (`pruefstand.arch_check`): Prüfung verbotener Schichtenimporte mittels Python-`ast`.
- Akzeptanzkriterien-Abdeckung (`pruefstand.spec_coverage`): Erkennung von Spezifikationskriterien in Testfunktionen und Kommentaren.
- SKILL.md-Parser mit Token-Budgetierung (`pruefstand.skills_md`): Einlesen von Agenten-Skills mit schmalem Frontmatter und Budgetbegrenzung.
- Deterministische Change-Dokumentation (`pruefstand.change_doc`): PR-Übersicht mit Markdown-Escaping und Mermaid-Abhängigkeitsdiff (`flowchart LR`).
- Pilot-Nachweisprotokoll (`docs/superpowers/plans/2026-11-06-github-pipeline-integration-pilot.md`).
- `factory-spec/v1` als Markdown: `pruefstand.spec` liest den Export aus SpecLab
  (YAML-Frontmatter, `## Ziel`, `## Nicht-Ziele`, `## Akzeptanzkriterien` mit
  `### AK-n` und Gegeben/Wenn/Dann). Die Erkennung erfolgt am Inhalt; JSON bleibt
  gültig. Ein `checksum`-Frontmatter-Feld wird geprüft, wenn es vorhanden ist.
- Nicht-Ziele gehen in den Modellkontext und in die Zusammenfassung von `pruefstand-spec check`.

### Fixed
- Die Markdown-Spec aus SpecLab wurde bisher abgelehnt, weil nur JSON gelesen wurde.


### Changed
- **Breaking:** factory-spec-Markdown wird im Paket `sdlc-contracts` geprüft (`factory_spec.parse(...).require_approved()`). Pipeline meldet die Fehlercodes des Parsers (z. B. `MISSING_CHECKSUM`, `CHECKSUM_MISMATCH`, `INCOMPLETE_CRITERION`). Eine fehlende Prüfsumme wird nicht mehr akzeptiert, Entwürfe werden mit `NOT_APPROVED` abgelehnt, und `- **Kritisch** ja` setzt `critical`.
- Die Kriterienbeschreibung lautet jetzt `Gegeben …; wenn …; dann …`.
- Die Schemas `report`, `agent-handoff` und `review-feedback` werden aus `sdlc-contracts/schemas/` gelesen.

### Deprecated
- factory-spec als JSON (`parse_spec`, `docs/SPEC.md`): meldet eine `DeprecationWarning`; das Format bleibt ein Jahr lesbar.

### Removed
- Verzeichnis `schema/` (die Schemas liegen im Paket `sdlc-contracts`).
## [1.0.0] – 2026-11-05

Erste stabile Version des read-only Prototyps. Die Berichtsschnittstelle
(`schema_version: 2`) ist unverändert; bestehende Berichte bleiben gültig.
Die Version bedeutet **stabil für den lokalen und CI-Einsatz**, nicht
Produktionsreife als Merge-Gate. Die Gates G2–G4 aus `ROADMAP.md` bleiben offen.

### Added
- `factory-spec/v1` als Review-Maßstab (`pruefstand.spec`): strikte Prüfung von
  Version, Ticket, Intent, Akzeptanzkriterien (eindeutige IDs, `critical`) und
  Kontextregeln; Größenlimit 200 000 Bytes, 100 Kriterien.
- `pruefstand-agent review --spec <datei>`: Kriterien gehen als Daten in den
  Modellkontext (Secret-Prüfung gilt auch hier). Ohne Spec oder ohne Modell
  weist der Bericht die Akzeptanzkriterien als nicht geprüft aus.
- `pruefstand-spec check <datei>`: validiert eine Spec vor dem Review.
- Anwendungsfälle mit Befehlen: `docs/USECASES.md`; Spec-Vertrag: `docs/SPEC.md`.
- Tests: Spec-Validierung, Modellkontext, CLI-Verhalten, Regelvorschläge, Versionskonsistenz.

### Changed
- Regelvorschläge (`pruefstand-rule-proposals`) schreiben nur die lokale
  Entwurfsdatei. Es gibt keinen Zustellungspfad: Der Empfänger und sein
  Schreibvertrag sind noch nicht vereinbart (`CLAUDE.md`, harte Regel).
- Versionsangaben in `pyproject.toml`, `pruefstand.__version__` und README stimmen überein.

### Fixed
- Ein HTTP-Fehler im GitLab-/Modellpfad wird jetzt geschlossen, bevor er als
  `IntegrationError` weitergegeben wird (keine ResourceWarnings mehr in der Suite).

### Known limits
- Keine Diff-Ansicht mit Befund-Sprung in der Review-Oberfläche (P1 im Fahrplan).
- Keine Live-Prüfung gegen GitLab, Modellprovider oder ACTOR/Skill-Plattform.
- Die Evaluation ist ein 10-Fall-Smoke-Test; Präzision und Recall sind nicht belegt.

## [0.4.0] – 2026-11-04

PR-Agent-Befehlsmodell auf Basis der v0.3-Bausteine; weiterhin read-only.

### Added
- `pruefstand-agent` mit den Befehlen `review`, `describe`, `improve`, `ask`,
  `update_changelog`, `compliance` und `help` (ein Werkzeug je Befehl in `tools/`).
- Geschichtete TOML-Konfiguration (`settings/configuration.toml`,
  `.pruefstand.toml`, `--abschnitt.schluessel=wert`) mit Schlüssel-, Typ- und
  Bereichsprüfung; Prompts in `settings/prompts.toml`.
- Diff-Parser und Kompression mit `__new hunk__`/`__old hunk__`-Zeilennummern;
  ausgelassene Dateien werden im Ergebnis genannt.
- Quellen: GitLab per `--mr_url` (nur unterhalb von `PRUEFSTAND_GITLAB_URL`),
  Diff-Datei, lokaler Git-Checkout (`--local`, gehärtete git-Aufrufe).
- `improve` mit Self-Reflection (zweiter Modellaufruf, Bewertung 0–10, Schwelle).
- `compliance` gegen Team-Checklisten in TOML; Regex-Regeln auch ohne Modell.
- Record/Replay von Modellantworten (`--record`, `--replay`) und
  `regression_run_cli --engine agent` für Prompt-Vergleiche.
- OpenRouter-Unterstützung: Routing nur zu Anbietern ohne Datensammlung, mit
  erzwungenem JSON-Modus, optional Zero Data Retention;
  `scripts/openrouter-smoke.ps1` für Tests mit synthetischen Diffs.
- Markdown- und JSON-Ausgabe; die Review-Oberfläche lädt `review`-JSON.
- CI-Artefakte `pruefstand-review.md` und `pruefstand-describe.md`.
- Dokumentation unter `docs/` (Agent, Integrationen, Berichtsvertrag), dieses Changelog.

### Changed
- README neu strukturiert (deutsch); Detailreferenzen nach `docs/` verschoben.
- Modellantworten: Fehlerobjekte in HTTP-200-Antworten und abgeschnittene
  Antworten werden abgelehnt; eine umschließende Markdown-Code-Fence wird toleriert.
- Versionsangaben in MCP-Client und SBOM stammen aus `pruefstand.__version__`.

### Fixed
- Secret-Scanner übernahm den Zeilenumbruch des `+++ b/`-Headers in den
  Dateipfad (sichtbar im Beleg; Befund-IDs von Secret-Funden ändern sich einmalig).
- Ein vom Modell wiederholter Befund führte zu doppelten IDs und damit zum
  Abbruch der Berichtsvalidierung.
- Gesamtgröße des Team-Kontexts ist im Agentenpfad wie im v0.3-Pfad auf
  100 000 Zeichen begrenzt.

### Security
- Ein Token wird nie an einen Host aus `--mr_url` gesendet.
- MR-Titel, -Beschreibung, Fragen, Checklisten und Team-Kontext werden vor
  einer Modellanfrage auf Secrets geprüft; Modelltexte mit Secret-Indikatoren
  werden verworfen; Markdown maskiert HTML aus Modelltexten.
- `config.publish_output=true` wird abgelehnt.

## [0.3.0] – 2026-10-27

### Added
- Opt-in-Adapter: GitLab-MR-Diffs (read-only), OpenAI-kompatibles Modell,
  Company Skill Platform, company-mcp, lokales Code-Wiki (`wiki/`).
- Agenten-Handoff-Artefakt, Feedback-Export der Review-Oberfläche,
  Regelvorschläge, Regressionseval-Format mit Runner und Scorer, SBOM-Erzeugung,
  Security-/Compliance-Evidenzregister.

### Security
- Head-SHA-Prüfung vor/nach dem Diffabruf, Größen- und Seitengrenzen, keine
  Weiterleitungen, redigierte HTTP-Fehler, Secret-Gate vor Modellübertragung.

## [0.2.0]

### Changed
- Report-Schema v2: `rule_id` Pflicht, `evidence` immer String; v1 wird abgelehnt
  (Migration in [`docs/BERICHTSVERTRAG.md`](docs/BERICHTSVERTRAG.md)).
