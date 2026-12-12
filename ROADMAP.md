# Prüfstand: Roadmap und Umsetzungsplan

Stand: 5. November 2026 · Status: **v1.0.0 – stabil für lokalen und CI-Einsatz (read-only). factory-spec/v1 als Review-Maßstab ergänzt, Regelvorschläge nur noch als lokale Artefakte. Live-Prüfung und unabhängige Evaluation stehen als Nächstes an**

## Kurzurteil & Ausgangslage

Der Stand eignet sich als **Technikprototyp und Bericht-Demo**, aber noch nicht als produktionsreifer Review-Dienst oder Merge-Gate.

**Aktueller Arbeitsstand (v0.4.0):**
- **PR-Agent-Befehlsmodell:** `pruefstand-agent` mit `review`, `describe`, `improve` (Self-Reflection), `ask`, `update_changelog`, `compliance` und `help`; TOML-Konfiguration und -Prompts, Diff-Kompression mit Zeilenankern, Quellen GitLab, Diff-Datei und lokales Git. Weiterhin read-only, alle Gates gelten. Details: [`docs/AGENT.md`](docs/AGENT.md).
- **Modellanbieter:** OpenAI-kompatibler Client inkl. OpenRouter (Routing ohne Datensammlung, erzwungener JSON-Modus, optional ZDR); Record/Replay und `--engine agent` für Prompt-Vergleiche im Regressionseval. Ein Live-Lauf gegen einen Anbieter steht aus (`scripts/openrouter-smoke.ps1`).

**Grundlagen aus v0.3.0:**
- **MVP-Entscheidung gezeichnet:** [`MVP_DECISION.md`](MVP_DECISION.md) definiert verbindliche Systemgrenzen, Zielgruppen, Ausschlussregeln, Provider-Matrix und Release-Gate-Schwellen.
- **GitLab-Adapter & Transport gehärtet:** Prüft den MR-Head-SHA vor und nach dem Diffabruf, bricht bei Commit-Wechsel oder Paginierungslimit (>20 Seiten) ab, fängt Rename/Delete/Binary-Diffs sauber ab und blockiert Weiterleitungen via `_NoRedirect`. HTTP-Fehler redigieren Tokens und vertrauliche Parameter.
- **MCP- & Skill-Platform-Clients:** Strikte HTTPS-Erzwingung, saubere MCP-Fehlerbehandlung (JSON-RPC `error` und Tool `isError`).
- **Regression-Scorer:** Prüft erwartete Befunde auch gegen den Dateipfad; Heuristik erkennt Credential-Namen mit Präfixen wie `payment_token`.
- **Regressionsdatensatz-Vertrag:** Schema, Validator und Vorlage sind synchronisiert (`dataset_version`, `label_policy_version`, Lizenz-/Transformationsprovenienz und 2-Reviewer-Regel).
- **Review-Oberfläche (`web/`):** Markiert Demo-Daten („Fiktive Beispieldaten“), grenzt Datenschutz ein, sortiert nach Schweregrad, filtert nach Kategorie/Schweregrad, durchsucht Text/Datei/IDs und exportiert Feedback lokal; CLI-Validator prüft und normalisiert das Feedback nach `sdlc-contracts/schemas/review-feedback.schema.json`.
- **Test-Status:** 300 Unit- und Vertragstests laufen lokal grün (Stand 7. November 2026, inkl. Markdown-Spec-Tests, GitHub-Workflow- und Action-Vertragstests). PEP 517 Build-System (`pyproject.toml`) und wiederverwendbare GitHub Action (`action.yml`) mit Composite-Runner und Marketplace-Branding sind vollständig implementiert; das synthetische Smoke-Eval besteht mit 10/10 Fällen.

| Dimension | Reifegrad | Begründung |
| --- | --- | --- |
| **Frontend** | Brauchbarer Prototyp | Statische Einzelseite für Beispielberichte, manuelle JSON-Prüfung und Feedbackexport; Diff-Kontext und Live-Anbindung fehlen. |
| **Verständlichkeit** | Gut für Demo | Zentrale Begriffe deutsch, Unsicherheit („keine kalibrierte Wahrscheinlichkeit“) transparent; Diff-Kontext und Quellennachweis je Befund noch offen. |
| **Backend** | Prototyp / CLIs | Agenten-CLI nach PR-Agent-Modell, lokale Python-CLIs, GitHub Action Runner und optionale Integrationsadapter; kein Webdienst, keine Datenbank, keine Benutzerverwaltung. |
| **Workflow** | Manuell / CI-Artefakt | CI scannt Diff und legt JSON- sowie Review-/Describe-Markdown ab; GitHub Action unterstützt SARIF 2.1.0 und `$GITHUB_STEP_SUMMARY`; Handoff und Regelvorschläge vorbereitet, aber noch nicht live verbunden. |
| **Tests** | 300 Tests (Python 3.12 / 3.13 in der GitHub-CI, 3.12 / 3.15 im GitLab-CI) | Unit-, Komponenten- und Transport-Vertragstests sind solide; Browserinteraktion, Live-GitLab-Pipeline, Live-Modellpfad und echte Regressionseval fehlen (Modellpfad nur mit simulierten und aufgezeichneten Antworten getestet). |
| **Eval-Daten** | Synthetisch (10 Fälle) | Bisher nur Heuristik-Smoke-Tests; keine unabhängig gelabelten Realdaten für Fehler, Tests oder Architektur. |

## Zielworkflow

```mermaid
flowchart LR
    A[Merge Request] --> B[Unveränderlichen Commit-Snapshot lesen]
    B --> C[Diff und freigegebene factory-spec/v1 laden]
    C --> D[Secret-Scan und deterministische Prüfungen]
    D --> E{Modell und Kontext freigegeben?}
    E -- Nein --> G[Bericht mit geprüften und nicht geprüften Bereichen]
    E -- Ja --> F[Teamregeln + Wiki + Modellprüfung]
    F --> H[Schema-, Commit- und Zeilenvalidierung]
    H --> G
    G --> I[JSON-Artefakt und Review-Oberfläche]
    I --> J[Mensch prüft Beleg im Diff]
    J --> K[Entscheidung / begründetes Feedback]
    K --> L[Versionierter Agenten-Handoff oder Regelvorschlag]
```

## Produktentscheidungen

1. **MVP-Grenze:** Genau ein GitLab-MR-Review für einen unveränderlichen Commit-Snapshot. Read-only, kein Autofix, keine Merge-Sperre des Produkts (die CI-Schranke für Sicherheitsbefunde gilt nach D8 für den GitHub-Workflow), keine ungeprüft veröffentlichten Kommentare und kein permanenter Repo-Index.
2. **Belegbare Befunde:** Jeder kritische Befund verlangt eine verifizierbare Zeile und einen Beleg (Scanner-/Testnachweis); ein reiner Modelltext gilt nicht als Beweis.
3. **Souveränität & Sicherheit:** Read-only als Standard. Modellaufrufe erfordern getrennte Source- und Provider-Freigaben. Fork-Pipelines erhalten keine Modellschlüssel oder Schreibzugriffe.
4. **Keine unüberprüften Anweisungen:** Diff, Tickets und Wiki-Seiten sind reine Daten. Modellantworten validiert ein striktes JSON-Schema; sie dürfen keine Berechtigungen erweitern.
5. **Belastbare Evaluation:** Keine Produktbehauptungen auf Basis des 10-Fall-Smoke-Evals; Schwellenwerte für Präzision/Recall werden vor dem Öffnen des Holdouts eingefroren.

## Priorisierter Umsetzungsplan

### P0 – Produktvertrag und Grundlagen absichern

1. **MVP-Entscheidung dokumentieren:** [Erledigt] Nutzer, Eingaben, Review-Kategorien, Ausschlussfälle, Datenschutzgrenze, GitLab-Zielversion und Erfolgsschwellen sind in [`MVP_DECISION.md`](MVP_DECISION.md) verbindlich festgelegt.
2. **Review-Maßstab definieren:** Schnittstelle zu `factory-spec/v1` (aus SpecLab) bzw. Ticket-Akzeptanzkriterien dokumentiert in [`MVP_DECISION.md`](MVP_DECISION.md); ohne Spec können nur syntaktische Heuristiken bewertet werden. Stand 5. November: Der Markdown-Export aus SpecLab wird gelesen (mit Prüfsumme). (Pontix ist seit 12.12.2026 nicht mehr Teil des Portfolios.)
3. **Daten- und Providerfreigabe:** [Erledigt] Freigabematrix (On-Premise/Loopback vs. EU-Cloud vs. Fork-Ausschluss) in [`MVP_DECISION.md`](MVP_DECISION.md) und [`THREAT_MODEL.md`](THREAT_MODEL.md) definiert.
4. **Adapter live härten:** [Erledigt]
   - GitLab-Diff-Konsistenz gegen echte Head-Shifts, Paginierungs- und Größenlimits sowie komplexe Diffs (Rename/Delete/Binary) geprüft.
   - MCP- und Skill-Platform-Antworten unter Timeout-, Redirect- (`_NoRedirect`) und Fehlercodes stubsicher getestet.
   - Modellguard: Prüft, dass entfernte und Kontextzeilen keine Secrets exponieren.

**Abnahme:** MVP-Entscheidungsdokument gezeichnet; alle 73 Adapter- und Vertragstests im CI-Lauf grün; kein Netzwerkaufruf ohne explizites Opt-in.

### P0 – Isolierten GitLab-Vertikalschnitt validieren

1. Testprojekt in isolierter GitLab-Instanz mit kurzlebigem, unprivilegiertem Runner anlegen.
2. Stufe 1: Nur MR-Diff → deterministischer Scanner → validiertes JSON-Artefakt aktivieren.
3. Grenzfälle testen: Fork-Pipeline, leere Diffs, Rename/Delete, große Diffs (>5 Mio. Zeichen), ungültige Tokens (401/403) und Force-Pushes während des Laufs.
4. Stufe 2: Erst nach grünem Scan-Only-Lauf den Modellpfad mit synthetischen Testfällen hinzuschalten.

**Abnahme:** Testprotokoll mit GitLab-/Runner-Version; nachweislich korrekte SHA-Bindung; keine Geheimnisse in Artefakten oder Logs.

### P0 – Bewertbare Regressionsevaluation aufbauen

1. 30–50 rechtmäßig nutzbare Fälle sammeln (synthetisch, public oder autorisiert-privat), mehrere Sprachen, Bugs, Security und echte Negativfälle.
2. Unabhängiges Double-Labeling durch zwei Personen mit dokumentierter Adjudikation (`eval/regression/manifest.schema.json`).
3. Strikte repository-basierte Trennung in Train, Validation, Test und gesondert berechtigten Holdout.
4. Scorer (`pruefstand.regression_eval`) für Precision/Recall, 95%-Wilson-Intervalle, Falsch-Positive je 100 Fälle und kritische Falsch-Negative nutzen.

**Abnahme:** Reproduzierbarer Evaluierungslauf auf eingefrorenem Datensatz mit ausgewiesenen Stichprobengrößen und Konfidenzintervallen.

### P1 – Review-Oberfläche verständlicher und arbeitsfähig machen

1. **Diff-Kontext:** Befunde direkt neben dem betroffenen Diff-Ausschnitt anzeigen, Sprung zur Zeile.
2. **Quellen-Transparenz:** Je Befund ausweisen, ob er von Heuristik, Test oder Modell stammt; Kontextlücken offenlegen.
3. **Barrierefreiheit & UX:** Vollständige Tastaturbedienung, sichtbarer Fokus, Screenreader-Namen, Kontrast nach WCAG 2.2 AA und schmale Viewports absichern.
4. **Fehlerzustände:** Klare Handlungsempfehlungen bei ungültigen Berichten, Größenüberschreitungen oder fehlendem Kontext.

**Abnahme:** Fünf Entwickler können ohne Vorwissen Befunde, Belege und Grenzen korrekt interpretieren; protokollierte WCAG-2.2-AA-Prüfung.

### P1 – Betriebs- und Rückkanalverträge schließen

1. **Receiver-Vertrag mit ACTOR:** Versioniertes Übergabeschema für Befunde und Handoff-Artefakte mit Idempotenz und Auditpfad vereinbaren.
2. **Receiver-Vertrag mit Skill-Plattform:** Format für wiederkehrende Regelvorschläge definieren; menschliche Freigabe vor Aktivierung erzwingen.
3. **CI-Betriebskanal:** Strukturierte Metadaten für CI-Fehler, Timeouts und Modellverweigerungen definieren.

**Abnahme:** Zwei abgestimmte Vertragsschemata und Freigaben der beteiligten Schnittstellenteams.

### P2 – Security- und Compliance-Schicht härten

1. **SBOM & Dependencies:** Abhängigkeiten und Lockfile-Management beim Übergang auf den Zielstack definieren; CycloneDX-Artefakt automatisieren.
2. **Regelmäßige Scans:** GitLab-SAST- und Dependency-Scanning-Jobs in der Pipeline verankern.
3. **Evidenzregister:** `security/evidence-register.json` schrittweise mit echten Nachweisen und benannten Reviewern für CRA, ISO 27001 und DORA füllen.
4. **Lizenzdokumentation:** Projektlizenz und Third-Party-Lizenzen formalisieren.

## Testmatrix für reale Szenarien

| Bereich | Zu testende Situationen |
| --- | --- |
| **GitLab** | Leerer MR, viele Diff-Seiten, Rename/Delete/Binary, Fork-Pipeline, 401/403, Rate-Limit, Force-Push während des Laufs, Merge des Zielbranches |
| **Scanner** | Platzhalter, Testschlüssel, mehrzeilige Secrets, neue/entfernte Zeilen, Code-Kommentare, ungewöhnliche Dateinamen, Größen- und Zeilenlimits |
| **Spec-Kontext** | Gültiges `factory-spec/v1`, fehlerhafte Spec, fehlende Kriterien-ID, widersprüchliche Akzeptanzkriterien, fehlendes Ticket |
| **Modell/Kontext** | Prompt-Injection in Diff/Wiki/Skill, Secret-Indikator blockiert Aufruf, Provider-Ausfall/Timeout, ungültiges JSON, falsche Zeile/Datei, Abstention |
| **Menschliche Nutzung** | Befund hilfreich, Falsch-Positiv, bereits bekannt, Kontext fehlt, Begründungspflicht bei Ablehnung, lokaler Export |
| **Betrieb & Security** | Fork ohne Secrets, Artefakt-Aufbewahrung/Löschung, CI-Konfigurationsänderung, SBOM-Generierung, Lizenzprüfung |

## Technischer Zielstack & Versionspolitik

- **Kern-Engine:** Prototyp Python ≥ 3.12 (Standardbibliothek); Zielstack für Produktion: Java 25 LTS / Spring Boot (bzw. Spring AI) erst nach erfolgreicher Validierung des Vertikalschnitts beginnen.
- **Frontend:** Prototyp statisches HTML/CSS/JS ohne Framework; React/TypeScript erst evaluieren, wenn Dashboard- und Mehrmandanten-Anforderungen dies erfordern.
- **Container & CI:** Alpine-Basisimages exakt per Digest pinnen; unprivilegierte, isolierte Runner; keine Netzwerkverbindung während der Diff-Analyse.
- **Versionierung:** Modell-IDs, Prompt-Versionen, Regelwerke und JSON-Schemata strikt versionieren; keine dynamischen `latest`-Referenzen.

## Release-Gates

- **G0 Discovery:** Zielnutzer, Workflow, Datenklassifikation und MVP-Scope bestätigt.
- **G1 Safe Prototype:** Read-only-Betrieb, minimierte Rechte, gehärtete Heuristiken, Threat Model geprüft.
- **G2 Quality Gate:** Regressionsevaluation erreicht vereinbarte Präzision/Recall-Ziele vor dem Öffnen des Holdouts.
- **G3 Pilot Gate:** Entwicklerteam bewertet reale MRs; Barrierefreiheit, Datenschutz und Feedback-Schleife abgenommen.
- **G4 Write Actions:** Erst nach separatem Sicherheitsaudit und Receiver-Vertrag automatische Kommentare oder Gates zulassen.
