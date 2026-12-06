# Prüfstand – Produkt- und Spec-Analyse (November 2026)

> **Hinweis (6. Dezember 2026):** Diese Analyse ist ein Momentbild vom 7. November. Inzwischen: 362 statt 300 Tests, grün; die ACTOR-Zustellung ist im Code gegen den Empfänger abgeglichen (kein Live-Test); `data-init` baut mit Java 25 und Spring Boot 4.2.0. Punkte aus Abschnitt 3.2 (W5) und 4.2 können dadurch veraltet sein.

Stand: 7. November 2026. Grundlage: `MVP_DECISION.md`, `docs/SPEC.md`, `docs/USECASES.md`, `ROADMAP.md`, `TODO.md`, `README.md`, `.github/workflows/pruefstand.yml`, der Code in `src/pruefstand/` und die Tests.

## 1. Kurzfazit

Prüfstand hat ein seltenes Fundament: stdlib-only, read-only, Befunde mit Zeilenbeleg, klare Datengrenzen und ein Nachweis-Denken, das in regulierten Branchen gefragt ist. Die Schwäche liegt nicht im Code, sondern in den Aussagen: Mehrere Dokumente beschreiben einen anderen Stand als den tatsächlichen, und der KI-Teil, der den Namen trägt, ist im Standardbetrieb abgeschaltet und nicht gemessen. Wer das Produkt verkaufen will, muss zuerst die Belege liefern, die heute fehlen.

## 2. Was bereits stark ist

- **Belegpflicht:** Jeder Befund braucht eine Fundstelle; Modellbefunde ohne Zeile auf einer hinzugefügten Zeile werden verworfen.
- **Datengrenze:** Modell aus, bis Quellcode und Anbieter ausdrücklich freigegeben sind; Secret-Treffer blockieren die Übertragung.
- **Read-only by design:** keine Kommentare, Labels, Commits. Das ist für Auditoren leicht zu erklären.
- **Härtung:** DTD-/Entity-Ablehnung in Maven-POMs, Redirect-Schutz, Schema-Schutz für URLs, SHA-Bindung gegen Head-Wechsel, verifizierte Tool-Checksums in CI.
- **Nachweisbausteine:** SBOM (CycloneDX), Lizenzrichtlinie, Threat-Model-Gate, Evidenz-Register ohne Konformitätsaussage.
- **Spec-Vertrag:** `factory-spec/v1` mit Prüfsumme und klaren Fehlerregeln (`docs/SPEC.md`).

## 3. Probleme, Widersprüche und Unverständliches

Sortiert nach Gewicht. Behoben sind die Punkte mit „behoben“.

### 3.1 Sicherheit und Vertrauen

| # | Befund | Stelle | Status |
| --- | --- | --- | --- |
| S1 | Doku-only-PRs (`**.md`, `docs/**`) übersprangen den **gesamten** Workflow, also auch den Secret-Scan. Ein Schlüssel in einem README wäre nie geprüft worden. | `pruefstand.yml`, `paths-ignore` | **behoben** (PR fix/ci-scope-and-spec) |
| S2 | Semgrep und Bandit prüfen nur `src/`. `tests/`, `scripts/`, `action.yml` und Workflows bleiben ungeprüft. Ein Secret in einem Testskript wird vom SAST-Teil nicht gesehen; der Gitleaks-Lauf deckt das nur über die Commit-Range ab. | `pruefstand.yml`, Semgrep und Bandit-Befehle | offen |
| S3 | Das Pilotprotokoll behauptete vier bestandene Szenarien, von denen drei nie liefen (Fork, Secret, Diff-Limit). Das ist ein Vertrauensschaden, wenn es jemand liest. | `docs/superpowers/plans/…-pilot.md` | **behoben** (Protokoll ersetzt) |
| S4 | Architekturregeln fielen im Workflow auf `examples/architecture.toml` zurück. In Kundenrepos galten dann Prüfstand-eigene Regeln. | `pruefstand.yml`, Schritt „Extract base configuration“ | **behoben**: nur `architecture.toml` aus dem Base-Branch; eigene Regeln liegen im Repo-Root |

### 3.2 Widersprüche zwischen den Dokumenten

| # | Widerspruch | Dokumente | Empfehlung / Status |
| --- | --- | --- | --- |
| W1 | MVP schloss eine „automatische Merge-Sperre“ aus; die CI blockiert bei Secrets und Semgrep. | `MVP_DECISION.md` §2, D8 | **behoben**: D8 legt die CI-Schranke fest, Produkt-Merge-Sperre bleibt aus. |
| W2 | MVP §2: „genau **ein** GitLab-MR“. D1 (GitHub) ist entschieden, aber die MVP-Grenzen wurden nicht angepasst. | `MVP_DECISION.md` §2 und §8 | **behoben**: Plattformzeile um GitHub erweitert. |
| W3 | MVP §6 verlangt `--network none`, Read-only-Dateisystem und Ephemeral-Runner. Für den GitHub-Workflow ist das nicht belegt. | `MVP_DECISION.md` §6 | **behoben**: Runner-Anforderungen für GitHub Actions und GitLab präzisiert. |
| W4 | USECASES: „Merge-Sperren nicht im Umfang“. | `docs/USECASES.md` | **behoben** (mit D8 präzisiert). |
| W5 | Testzahlen in CLAUDE.md und README (210) stimmen nicht mit dem Stand überein. | `CLAUDE.md`, `README.md` | **behoben** (300); künftig nicht hart verdrahten. |
| W6 | ROADMAP P0 „Bewertbare Regressionsevaluation“ ist offen; MVP §7 verlangt Präzision ≥ 80 % (Wilson 95 %). Es gibt nur 10 synthetische Fälle. Die Schwelle ist nicht gemessen. | `ROADMAP.md`, `MVP_DECISION.md` §7 | Bis zur Messung keine Präzisions-Aussage nach außen. |

### 3.3 Spec-Verarbeitung

| # | Problem | Folge | Status |
| --- | --- | --- | --- |
| P1 | CI las nur `factory-spec.json`. D7 nennt aber den SpecLab-Markdown-Export als primäre Quelle. | Der Hauptfall (SpecLab) wurde in CI nie geprüft. | **behoben**: `.md` zuerst, dann `.json` |
| P2 | Spec-Abgleich in CI verschluckte jeden Fehler (`except Exception: pass`). | Ein defekter Spec erschien als „alles in Ordnung“. | **behoben**: Hinweis im Bericht und Warnung im Log |
| P3 | `coverage()` prüft nur **geänderte** Testdateien. Ein Kriterium, dessen Test seit Monaten unverändert existiert, erschien als „nicht belegt“. Das ist ein falsch-negatives Signal. | Bericht zeigt „0/1 belegt“ für ein gedecktes Kriterium. | **behoben**: Repo-weite Suche in `tests/`, Herkunftskennzeichnung („im PR geändert“ vs. „bestehender Test“) |
| P4 | Das Markdown-Format hat kein `critical`-Feld. Alle Kriterien gelten als nicht kritisch. In CI blockiert damit nie ein Spec-Verstoß. | Der Spec-Abgleich hat keine Konsequenz. | offen: `critical` oder Gate-Regel für Kriterien festlegen |
| P5 | Name-Matching (`AC-1` im Testnamen) ist kein Beweis. Das steht im Plan, aber nicht in der Berichtsüberschrift. | Überhöhte Erwartung bei Kunden. | **behoben**: Erläuterungshinweis zum Namens-/Textabgleich in Berichtsabschnitt aufgenommen |
| P6 | D7 nennt GitHub-Issues als zweite Quelle. `fetch_github_issue` existiert, wird aber nirgends aufgerufen. SKILL.md-Regeln (Task 13) ebenfalls nicht. | Plan-Abnahme wirkt vollständiger als der Stand. | offen |

### 3.4 Architektur und Code

Positiv: Jede Fähigkeit hat ein eigenes Modul und eine CLI, Eingaben sind begrenzt, Fehler haben Exit-Codes.

Schwächen, nach Gewicht:

1. **Viele kleine CLIs.** Es gibt rund zehn `*_cli.py`-Einstiege. Für CI sind das zu viele Schritte mit eigener Fehlerbehandlung. Empfehlung: ein Einstieg `pruefstand pipeline` mit Teilbefehlen, die alle dieselben Ports nutzen.
2. **Ports und Adapter fehlen als Schicht.** Quellen (GitLab, GitHub, Diff-Datei, lokales Git), Scanner, Gates und Reporter sind nicht über eine gemeinsame Schnittstelle verbunden. Folge: Gate-Logik wird nicht überall angewendet (`evaluate_gate` nur im Action-Runner, nicht im Workflow).
3. **Workflow-Logik war Inline-Python.** Behoben für den Change-Doc-Schritt (`pruefstand.change_cli`, getestet). Der Schritt zum Zusammenstellen der Basis-Dateien enthält weiterhin Shell-Logik, die nicht getestet ist.
4. **Vertragstests des Workflows sind Textsuche.** Sie haben den Bandit-Fehler (`-f sarif`) nur durch eine Ausnahmeliste gefangen. Empfehlung: `actionlint` als gepinnter Container-Schritt; YAML-Struktur prüfen statt Zeichenketten.
5. **Doppelte Quellen für Konfiguration.** `.pruefstand.toml`, `architecture.toml`, `factory-spec.*` werden im Workflow an mehreren Stellen gelesen. Eine Funktion „Base-Branch-Artefakte holen“ wäre klarer.
6. **Dokumente driften.** Mehrere Dateien beschreiben denselben Sachverhalt. Empfehlung: pro Thema eine kanonische Datei, die anderen verlinken.

### 3.5 Verständlichkeit für Nutzer

- Begriffe „Prüfstand“, „Befund“, „Gate“, „Spec“, „Akzeptanzkriterium“ sind klar definiert, aber an zu vielen Stellen unterschiedlich benutzt (z. B. „Gate“ für CI-Schritt und für Policy-Modul).
- Die Startseite erklärt nicht in drei Sätzen, für wen das Produkt ist und was es nicht tut. Das ist die wichtigste Verbesserung für Außenwirkung.
- Der KI-Teil ist im Standard deaktiviert. Die Marketingsprache muss das ehrlich abbilden: Der Kern ist deterministisch.

## 4. Workflow und Testfälle

### 4.1 Gut abgedeckt (Unit- und Vertragstests)

- Limits (5 Mio. Zeichen, 250 000 Diff-Zeilen, 500 Funde) und Abbruch ohne Teilbericht.
- Maven-DTD/Entity-Ablehnung, Delivery-URL-Schema, Redirect-Blockade, Token-Scrubbing.
- Befund-Belege, Gate-Policy, SARIF ohne Secret-Text, Gitleaks-Normalisierung.
- Fork-Ausschluss für den Modellpfad (als Workflow-Bedingung), Pins, Digests, Concurrency.
- Architektur-CLI, Change-Dokument, Spec-Parser (Prüfsumme, Lückenlosigkeit der AK-Nummern).

### 4.2 Fehlt oder ist schwach

| Fall | Status | Vorschlag |
| --- | --- | --- |
| Fork-PR end-to-end | nicht gelaufen | Testfork, siehe Pilot-Protokoll |
| Secret in Doku oder Testdatei | nicht getestet, jetzt im Scan-Umfang | Synthetische Fixture im Probe-PR |
| Force-Push während des Laufs | nur Unit-Test für Head-SHA | Probe-PR mit Force-Push |
| Leerer Diff, nur Umbenennungen | Unit-Test im GitLab-Provider, nicht im Workflow | Eval-Fall |
| Große Diffs, Laufzeit p95 | nicht gemessen (MVP §7) | Lasttest mit realen PRs |
| Gate-Entscheidung im Workflow | nur Semgrep belegt (Probe #4) | Gitleaks-Probe nachziehen |
| Fehlerhafte Architekturregeln | jetzt getestet | — |
| Spec ungültig oder fehlend | jetzt getestet | — |
| Modellpfad mit echtem Anbieter | nicht vorhanden | erst nach D4 |

### 4.3 Entscheidungen, die der Workflow braucht

- Soll der Workflow Sicherheitsbefunde **blockieren** (heute ja für Secrets und Semgrep) oder nur berichten? MVP und README sagen „nein“.
- Soll die Architekturprüfung je Kunde konfiguriert sein (empfohlen) statt Beispielregeln zu verwenden?

## 5. Zielgruppen

| Priorität | Gruppe | Schmerz | Was Prüfstand liefert |
| --- | --- | --- | --- |
| 1 | QS- und Compliance-Teams in DACH-Banken, Versicherungen, Automotive | Nachweis, dass Anforderungen umgesetzt und Sicherheitsregeln geprüft wurden (CRA, ISO 27001, DORA, ISO/SAE 21434) | Spec-Abgleich, Belegbericht, SBOM, Evidenz-Register |
| 2 | Platform- und DevSecOps-Teams mit GitHub Enterprise oder GitLab Self-Managed | Viele Tools, wenig Übersicht, keine Daten nach außen | Ein Workflow, lokal laufend, Modell optional |
| 3 | Tech Leads in Mittelstand-Entwicklungsteams | Reviewzeit, Secret-Leaks in Pull Requests | Schnelle Vorprüfung, Change-Dokument für PRs |
| 4 | Open-Source-Maintainer | Kostenloser, lokaler Check mit Marketplace-Action | Free-Tier über die Action |
| 5 | Beratungen und Auditoren | Vorbereitung von Nachweisen für Kunden | Evidenzbündel, Mapping, ohne Konformitätsaussage |

## 6. USP

**Kurz:** Der einzige lokal betreibbare Review, der jede Aussage an eine Zeile im Diff oder an eine Anforderung bindet und daraus einen Nachweis für Audits macht.

Abgrenzung zum Markt (Stand Ende 2026, grobe Einordnung, vor Veröffentlichung prüfen):

| Kategorie | Beispiele | Stärke | Lücke, die Prüfstand besetzen kann |
| --- | --- | --- | --- |
| LLM-Reviewer, OSS | PR-Agent | Breite Befehle, Kommentare, Community | Schreibt Kommentare; keine Nachweise; Modell im Kern |
| LLM-Reviewer, SaaS | CodeRabbit, Greptile, Qodo | Ausgereifte UX, schnell | Daten verlassen das Haus; Nachweis fehlt |
| Scanner | SonarQube, Snyk, Semgrep, CodeQL | Tiefe Regeln, Enterprise-Support | Keine Anforderungsbindung; kein Review-Bericht |
| Plattform | GitHub Advanced Security | Integration | Lizenzpflicht; Spec-Abgleich fehlt |

Wo Prüfstand **nicht** gewinnt: bei der Qualität der KI-Befunde (nicht gemessen) und bei der Bedienung (ein Entwickler braucht heute Einarbeitung).

## 7. Aktivitäten

### 7.1 Sofort (Belege schaffen)

1. **Eval-Datensatz:** 30 bis 50 reale, anonymisierte PRs mit zwei unabhängigen Labels. Ohne das gibt es keine Präzisionsaussage (MVP §7).
2. **Benchmark gegen PR-Agent** (D6) auf denselben Fällen, veröffentlichtes Protokoll mit Wilson-Intervallen. Das ist der stärkste Vertrauensbeweis.
3. **Pilot-Protokoll** wie in Abschnitt 4.2 mit echten Run-IDs.
4. **Signierte Releases:** `cosign` oder GitHub-Attestations, `SECURITY.md`, öffentliche Threat-Model-Zusammenfassung.

### 7.2 Kurzfristig (Produktreife)

- Ein Einstieg `pruefstand pipeline` und klare Port-Schicht (Abschnitt 3.4).
- Repo-weite Testsuche für den Spec-Abgleich, mit Herkunft je Beleg (P3).
- Ein Befehl `pruefstand doctor`, der Konfiguration, Tokens und Berechtigungen prüft, ohne Secrets auszugeben.
- Demo-Repository mit einem Szenario je Befundtyp (Secret, Architektur, unerfüllter Akzeptanzkriterium).

### 7.3 Mittelfristig (Markt)

- **Design-Partner-Programm:** 3 bis 5 Teams, kostenlos im Gegenzug für gelabelte Fälle und wöchentliches Feedback.
- **Marketplace-Listing** der Action mit kurzer Einrichtung (ein Workflow, ein Secret-freier Start).
- **Fallstudien** nur mit Zustimmung und ohne Kundennamen, mit gemessenen Zahlen.
- **Fachkommunikation:** OWASP-Gruppen DACH, DevSecCon, Vorträge zu „Spec-Abgleich in CI“.
- **Partner:** Auditoren und Beratungen, die Nachweise für Kunden vorbereiten (ohne Konformitätsversprechen).

## 8. Kundengewinnung – Vorschlag

**Versprechen (ehrlich):** „Ein Workflow, der Sicherheits- und Architekturregeln prüft, jede Aussage an eine Zeile bindet und einen Nachweisbericht erzeugt, ohne dass Quellcode das Haus verlässt.“

**Einstieg:** Marketplace-Action → PR-Kommentar bleibt aus (read-only), Ergebnis im Step-Summary → Pilot mit einem Team.

**Preis (Vorschlag, nicht entschieden):**
- Kostenlos: öffentliche Repos, Scanner-Teil, Berichte ohne Modell.
- Team: Modellpfad mit freigegebenem Anbieter, Spec-Abgleich, Änderungsbericht.
- Enterprise: On-Premise-Modell, Support, Nachweisbündel für Audits, SLA.

**Kanäle:** Marketplace, GitHub-Discussions, Fachartikel mit echten Zahlen, persönliche Gespräche mit QS-Verantwortlichen in DACH.

**Messgrößen:** Anzahl aktiver Repos, Befunde je 100 Zeilen, Anteil angenommener Befunde (Feedback), Zeit bis zum ersten grünen Lauf, Anteil Pilot → Vertrag.

## 9. Offene Entscheidungen (für dich)

1. **Plattform-Priorität:** GitHub zuerst (Marketplace-Reichweite) oder GitLab (Pontix)?
2. **Blockieren oder berichten:** Soll die CI Sicherheitsbefunde blockieren? Dann müssen MVP und README angepasst werden (W1).
3. **Spec-Abgleich:** Repo-weit prüfen (P3) und Kriterien mit Gate-Wirkung (P4)?
4. **Zielgruppe zuerst:** DACH-Compliance-Teams (höherer Preis, lange Zyklen) oder Mittelstands-Teams (schnellere Erfolge, mehr Konkurrenz)?
5. **Modellanbieter:** Welcher Anbieter wird in die Matrix aufgenommen (D4)? Ohne Entscheidung bleibt der KI-Teil ein Replay-Bericht.
