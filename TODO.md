# TODO – Prüfstand (KI-Review-Pipeline)

Quelle: `C:\Develop\SDLC\Projektuebersicht.docx`, Kapitel 8 und 9. Die Nummern entsprechen der Reihenfolge aus Abschnitt 9.3 (1 = zuerst). Die Einordnung ist eine Einschätzung.

Die verbindliche Systemgrenze ist in [`MVP_DECISION.md`](MVP_DECISION.md) festgelegt. Die ausführliche Reifegradbewertung und die nächsten Umsetzungsschritte stehen in [`ROADMAP.md`](ROADMAP.md). Stand lokale Tests (29.12.2026): **410 passed, 85 subtests passed**.

## Offen nach der Action-Überarbeitung (22.12.2026)

- [ ] Live-Lauf in einem fremden Test-Repository: Pull Request, Fork, flacher Checkout, Markdown-Spec. Lokal nachgestellt, auf GitHub nicht gelaufen.
- [x] Spec und Architekturregeln in der Action aus dem Ziel-Branch lesen.
- [x] Bei `push` den ganzen Push prüfen, nicht nur den letzten Commit.
- [ ] Secrets finden, die ein Commit einfügt und ein späterer im selben Bereich wieder entfernt (Prüfung je Commit).
- [x] Wirkungslose Eingabe `github-token` entfernt.
- [ ] Versions-Tag veröffentlichen, damit Teams nicht `@main` einbinden.
- [ ] Entscheidung: Sollen kritische Kriterien ohne Test standardmäßig blockieren? Betrifft D8.

## Vorrang aus Kapitel 8

- [ ] An echte Merge Requests anschließen: GitLab-API, LLM-Aufruf, gelabelter Eval-Datensatz, CI-Test in einer isolierten GitLab-Instanz.
  - Vorbereitet: read-only GitLab-Diffclient, optionaler OpenAI-kompatibler Modellclient, explizite Opt-in-Konfiguration und gehemmte Übergabe bei Secret-Treffern.
  - Lokal gehärtet: GitLab-Head-SHA wird vor/nach dem Diffabruf geprüft; Rename/Delete/Binary-Diffs abgefangen; Paginierungs- (>20 Seiten) und Größengrenzen (>5 MB) erzwungen; `_NoRedirect` blockiert Weiterleitungen; HTTP-Fehler melden keine Tokens/URLs; Regressionstreffer müssen denselben Dateipfad haben; Credential-Namen mit Präfix wie `payment_token` werden erkannt. Regression-Manifest, Scorer, Runner und Schemata sind vollständig synchronisiert. Alle Tests bestehen auf gepinnten Python-Images (3.12/3.15).
  - Offen: Live-MR und Modellprovider in isolierter GitLab-Instanz testen; unabhängigen lizenzierten Eval-Datensatz sammeln; CI-Job und Pipeline in einem isolierten GitLab-Testprojekt validieren.

## PR-Agent-Angleichung (v0.4.0)

- [x] Befehlsmodell nach PR-Agent: `pruefstand-agent review|describe|improve|ask|update_changelog|compliance|help`, TOML-Konfiguration und -Prompts, read-only Provider (GitLab, Diff-Datei, lokales Git), Diff-Kompression mit Zeilennummern, Markdown-/JSON-Ausgabe. Alle Gates (Secret-Scan zuerst, doppelte Modellfreigabe, Zeilenanker) gelten weiter.
- [x] Self-Reflection für `improve`, konfigurierbare Labels in `describe`, Compliance-Checklisten, Record/Replay, `regression_run_cli --engine agent`, OpenRouter-Routing ohne Datensammlung; Review-Oberfläche lädt `review`-JSON.
- [x] Dokumentation: README (deutsch), `docs/AGENT.md`, `docs/INTEGRATIONEN.md`, `docs/BERICHTSVERTRAG.md`, `CHANGELOG.md`.
- [ ] **Live-Modelltest:** `OPENROUTER_API_KEY` setzen und `scripts/openrouter-smoke.ps1 -Model <slug>` ausführen; Ergebnisse auswerten, Aufzeichnung (`model.jsonl`) ablegen. Erst danach Prompts auf `train`/`validation` vergleichen.
- [ ] Anbieterfreigabe: OpenRouter bzw. Zielanbieter in die Provider-Matrix (`MVP_DECISION.md`) aufnehmen, bevor echter Quellcode übertragen wird.
- [ ] Agenten-CI-Job (`pruefstand-review.md`, `pruefstand-describe.md`) in einem isolierten GitLab-Testprojekt validieren.
- [x] Paketinstallation (`pip install`) der Einstiegspunkte getestet; Build-Backend in `pyproject.toml` festgelegt (`setuptools.build_meta`, `[build-system]`, `[tool.setuptools.packages.find]`).
- [ ] Bewusst offen, braucht Receiver-Vertrag und Security-Review: Veröffentlichen als MR-Kommentar (`publish_output`), Webhook-Betrieb, Labels am MR setzen, Changelog committen, übernehmbare Vorschläge.

## 1. Befund-Rückkanal und Team-Regeln

- [x] Befunde an den Agenten zurückmelden (Prüfstand → ACTOR):
  - Vorbereitet & implementiert: versioniertes Handoff-Artefakt unter `sdlc-contracts/schemas/agent-handoff.schema.json` mit stabiler `handoff_id`; Handoff-Dispatcher (`pruefstand.handoff`, `handoff_cli.py`) mit `--deliver-url`, `--actor-url`, `--expected-head-sha`, `--max-attempts` und den Umgebungsvariablen `PRUEFSTAND_ACTOR_URL` sowie `PRUEFSTAND_ACTOR_TOKEN`. Der Dispatcher sendet `agent-handoff.json` per HTTP POST an ACTOR (`POST /api/v1/work/agent-handoff`), wiederholt vorübergehende Fehler begrenzt und schreibt danach `<ausgabe>.dead-letter.json`. Ein abweichender Commit-SHA stoppt die Zustellung vor dem HTTP-Aufruf. Fehlt das Dienst-Token oder besteht es nur aus Leerzeichen, lehnt der Dispatcher vor dem HTTP-Aufruf mit dem Grund `missing_actor_token` ab.
  - Vollständig getestet mit Unit-Tests in `tests/test_handoff.py` (stabile `handoff_id`, Ablehnung, Wiederholung, Dead-Letter).
- [ ] Team-Regeln aus der Skill-Plattform und Wissen aus company-brain als Prüfkontext einbinden, z. B. „Zahlungsdaten nie loggen“.
  - Vorbereitet: lesender Adapter für die Company Skill Platform (`/api/skills/search`), company-mcp-MCP (`skill_search`/`load_skill`) und lokaler Wiki-Markdown-Leser (`PRUEFSTAND_WIKI_DIR`, Ordner `wiki/` aus company-brain-Konvention).
  - Offen: URL, Tenant/Projekt, Token und Wiki-Verzeichnis sicher konfigurieren und gegen die echten Dienste vertraglich prüfen.
- [x] Wiederkehrende Befunde als Regelvorschlag an company-mcp übergeben.
  - `pruefstand-rule-proposals` erstellt Entwürfe ab Vorkommen über mehrere Projekte und schreibt sie lokal.
  - `pruefstand-submit-proposals` sendet geprüfte Entwürfe opt-in an `POST /api/v1/rule-proposals` (`proposal_submit.py`). Ohne Token oder URL bleibt die Übergabe lokal.
  - Offen: URL, Tenant und Token gegen den echten company-mcp-Dienst setzen und den Live-Lauf prüfen.

## 3. Sicherheits- und Compliance-Schicht

- [ ] SAST, Dependency-Scan, SBOM, Lizenzprüfung und Threat-Modeling pro Feature ergänzen. Secret-Scan ist schon vorhanden.
  - Vorbereitet: GitLab-SAST-/Dependency-Scanning-v2-Vorlagen, CycloneDX-SBOM-Job und Threat-Model-Vorlage. Ein Feedback-Feature-Modell ist als Draft unter `security/FEATURE_THREAT_MODEL_FEEDBACK.md` erstellt; lokaler SBOM-Generator und offline Trivy-Secret/Lizenz-Check wurden ausgeführt.
  - Offen: unterstützte Lockfiles/Abhängigkeitsauflösung und Projektlizenz klären; Abdeckung, Lizenzbefunde und Scannerverfügbarkeit in der Ziel-GitLab-Instanz validieren.
  - Ergänzt: CI prüft das erzeugte CycloneDX-Dokument auf Format und Anwendungskomponente; unaufgelöste direkte Abhängigkeiten werden kenntlich gemacht. Das ersetzt weder eine Lockfile-Auflösung noch eine CVE-Prüfung.
  - Ergänzt: Eine offline Lizenzrichtlinie blockiert jetzt Copyleft- und nicht erkannte Lizenzen. Fehlende Lizenzen werden gemeldet. Das ist kein CVE-Scan und kein Lockfile-Scan.
  - Ergänzt: Ein lokales Threat-Model-Strukturgate ist vorhanden, nicht zugewiesene Owner werden gemeldet, und das ist kein CVE-Scan und kein Live-GitLab-Befund.
  - Ergänzt: Ein Merge-Request-Diff kann das Gate auf sensible Pfade anwenden, und ein fehlender Diff lässt die Pipeline nicht fehlschlagen.
  - Ergänzt: Direkte Abhängigkeitsnamen aus pom.xml und package.json können inventarisiert werden; Lockfile-Auflösung und CVE-Lookup fehlen weiterhin.
- [ ] Nachweise für CRA, ISO 27001 und DORA an einer Stelle sammeln.
  - Vorbereitet: `security/evidence-register.json` mit offenem Status, Quellenreferenzen und Ablagefeldern.
  - Offen: Geltungsbereich und Anwendbarkeit mit zuständigen Stellen klären, echte Nachweise sammeln und verantwortliche Prüfer benennen. Der Registerstart ist keine Konformitätsaussage.

## 4. Gemeinsame Agenten-Evaluation

- [ ] Eval-Datensatz so aufbauen, dass er als Basis für Regressionsläufe bei Modell- und Skill-Wechsel dient.
  - Vorbereitet: repository-getrenntes Fallformat, Metadaten für Modell/Prompt/Regeln/Skills, Zeilenbereichs-Matching und Präzisions-/Recall-/Wilson-Auswertung; synchronisierte Schemata und Vorlagen mit Versionierung und Provenienz.
  - Offen: lizenzierte Fälle unabhängig doppelt labeln und adjudizieren; Holdout getrennt halten. Im Repository sind weiterhin nur zehn synthetische Smoke-Fälle.

- [ ] Kontextadapter absichern: Host-Allowlist fuer company-mcp/Skill Platform, keine lokalen Hosts/IPs, Redirect-Schutz und Antwortlimit ergaenzt; Integration gegen echte Staging-Dienste noch ausstehend.
