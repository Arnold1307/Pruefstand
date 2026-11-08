# Prüfstand: MVP-Entscheidungsdokument (Product Boundary & System Contract)

Stand: 27. Oktober 2026 · Version: 1.0 · Status: **G0 / G1 Abnahme**

Dieses Dokument legt die verbindlichen Produkt-, Sicherheits- und Schnittstellengrenzen für das Minimum Viable Product (MVP v0.3.0+) des Prüfstands fest. Es schließt Fehlinterpretationen über Automatisierungsgrade, Datenabflüsse und Leistungsversprechen vor der Live-Erprobung aus.

---

## 1. Zielnutzer & Problemraum

- **Primäre Zielgruppen:**
  1. *Entwickler & Reviewer* in regulierten Branchen (Finanzwesen, Versicherungen, Automotive, Öffentlicher Sektor im DACH-Raum), die Merge Requests in GitLab Self-Managed bearbeiten.
  2. *Tech Leads & QS-Verantwortliche*, die sicherstellen müssen, dass Intent (Spezifikation/Ticket) und Sicherheitsregeln vor dem Merge eingehalten werden.
  3. *Security & Compliance Officer*, die revisionssichere Nachweise (z. B. für CRA Art. 14, ISO 27001, DORA) über geprüfte Code-Änderungen benötigen.
- **Kernnutzen:**
  - Schnelle Vorprüfung von Merge Requests auf deterministische Sicherheitsverstöße (Secrets) und Intent-Abweichungen.
  - Befunde enthalten reproduzierbare Zeilen- und Code-Belege; reine LLM-Behauptungen ohne Verankerung im Diff werden verworfen.

---

## 2. MVP-Umfang & Systemgrenzen

| Dimension | Im MVP-Scope (v0.3.0+) | Explizit AUSSERHALB des MVP-Scope |
| :--- | :--- | :--- |
| **Systemzugriff** | Genau **ein** GitLab-MR oder GitHub-PR auf einen unveränderlichen Commit-Snapshot (`head_sha`). | Ganzes Repository indizieren, historische Branches scannen, Branch-übergreifendes Refactoring. |
| **Berechtigungen** | **Strikt Read-only.** Nur Lesezugriff auf MR/PR-Diffs via GitLab API (`JOB-TOKEN` oder Read-only Token) bzw. GitHub API (`GITHUB_TOKEN` mit `contents: read`). | Automatisches Schreiben von MR/PR-Kommentaren, Schließen von MRs/PRs, automatischer Merge. |
| **Aktion bei Befunden** | Bereitstellung eines validierten JSON-Berichtsartefakts und lokale Review-UI. CI-Ausnahme (D8): Secret- und SAST-Befunde mit Beleg lassen den GitHub-Job fehlschlagen. | Automatische Merge-Sperre durch das Produkt selbst (nur über den CI-Status) oder automatische Code-Fixes (Autofix). |
| **Codeausführung** | Keine Ausführung von fremdem/ungetestetem Quellcode im Scanner. | Dynamische Code-Ausführung oder Sandbox-Tests von Einreichungen in Fork-Jobs. |
| **Modellinteraktion** | Opt-in, standardmäßig deaktiviert. Übertragung wird bei Secret-Indikatoren hart blockiert. | Ungefilterte Übertragung von Diffs oder unbefugte Modellwahl ohne Quellcodefreigabe. |

---

## 3. Review-Kategorien & Ausschlussfälle

### Unterstützte Kategorien (`sdlc-contracts/schemas/report.schema.json`)
- `security`: Harte Sicherheitsbefunde (z. B. private Schlüssel, API-Tokens, Passwort-Zuweisungen).
- `bug`: Logische Fehler, Null-Pointer-Gefahren, Ressourcen-Leaks.
- `test`: Fehlende oder unzureichende Testabdeckung für geänderte Logik.
- `architecture`: Verletzung von Schichtenarchitektur oder verbotenen Abhängigkeiten.

### Nicht-Ziele (Ausschlussfälle)
- **Keine Stil- und Formatierungsbefunde:** Linter-Aufgaben (Black, Prettier, Checkstyle, Einrückung) sind Aufgabe lokaler Git-Hooks und Standard-CI-Linter, nicht der KI-Review-Pipeline.
- **Keine unbelegten Modell-Ratschläge:** Abstrakte Vermutungen ohne Zeilennachweis im Diff werden nicht als Befunde akzeptiert (`evidence` ist Pflichtfeld).

---

## 4. Review-Maßstab: `factory-spec/v1` & Ticket-Kontext

Ohne Spezifikation kann ein Review nur syntaktische Heuristiken prüfen, jedoch nicht die Frage beantworten: *„Setzt der Code die fachliche Anforderung korrekt um?“*

- **Spezifikationsformat:** `factory-spec/v1` (aus SpecLab / Pontix).
- **Strukturvertrag:**
  ```json
  {
    "spec_version": "factory-spec/v1",
    "ticket_id": "PROJ-1234",
    "intent": "Implement idempotent payment processing endpoint",
    "acceptance_criteria": [
      { "id": "AC-1", "description": "Payment requests with duplicate idempotency keys return HTTP 409", "critical": true },
      { "id": "AC-2", "description": "Never write raw credit card numbers or tokens to logs", "critical": true }
    ],
    "context_rules": ["security/no-credential-leakage", "payment/pci-dss-logging"]
  }
  ```
- **Fallback bei fehlendem Spec-Kontext:**
  Fehlt die Spec oder das Ticket, erzeugt der Prüfstand keinen fingierten Befund, sondern markiert den Bereich im Bericht transparent als `nicht geprüft / Spec-Kontext fehlt`.

---

## 5. Datenfreigabe- und Modellprovider-Matrix

Gemäß DSGVO, Betriebsvereinbarungen und Kunden-Governance gilt folgende Klassifikation:

| Quellcode-Klassifikation | Erlaubte Zielumgebung | Modell-Provider | Schutzmaßnahmen |
| :--- | :--- | :--- | :--- |
| **Streng vertraulich / Core-IP / Kundendaten** | Nur On-Premise / Lokales Netz | Lokales Modell (z. B. vLLM / Ollama auf eigenen GPUs oder Loopback `127.0.0.1`) | Keine Datenübertragung ins Internet; keine Logs von Payload. |
| **Interner Quellcode (Standard DACH-Enterprise)** | EU-Souveräne Cloud | EU-gehostete Endpunkte (z. B. Azure EU, AWS Frankfurt, Dedicated Endpoint) mit Data-Processing-Agreement (DPA) | Zero-Data-Retention-Garantie des Providers; `PRUEFSTAND_LLM_ALLOW_SOURCE=true` explizit erforderlich. |
| **Fork-MRs / Externe Kontributoren** | Isolierte CI | **Kein Modellzugriff.** | Keine Weitergabe von Tokens oder Quelltext an externe LLMs. |

**Harte Schutzregel:** Bei Erkennung potenzieller Credentials im gesamten Diff (auch gelöschte oder Kontextzeilen) wird die Modellweiterleitung sofort abgebrochen.

---

## 6. Zielplattform & Runner-Voraussetzungen

- **GitLab-Zielversionen:**
  - GitLab Self-Managed: v16.11 LTS, v17.x, v18.x, v19.x.
  - Nutzung standardisierter GitLab v4 REST-APIs (`/merge_requests/{iid}` und `/diffs?unidiff=true`).
- **GitHub-Zielumgebung:**
  - GitHub Actions auf ephemeren `ubuntu-latest`-Runnern (oder äquivalente ephemere Runner).
  - Nutzung der GitHub REST API (v3) für PR-Diffs mit strikter Head-SHA-Validierung.
  - Konfigurations-Isolation: `.pruefstand.toml`, `architecture.toml` und `factory-spec.*` werden ausschließlich aus dem Zielzweig (`origin/${{ github.base_ref }}`) geladen, um Manipulationen durch PRs auszuschließen.
- **Runner-Sicherheitsanforderungen (GitLab & GitHub):**
  - Ephemere Container-/VM-Runner (z. B. GitLab Kubernetes Executor, Docker-in-Docker mit Non-Root oder GitHub-hosted Runner).
  - Minimale Berechtigungen: `permissions: contents: read` (kein Schreibzugriff).
  - Kein `pull_request_target`-Workflow: Fork-PRs laufen isoliert über `pull_request` ohne Secrets und ohne Modellpfad.
  - Keine Docker-Socket-Mounts (`/var/run/docker.sock`).
  - Read-Only-Dateisystem mit TMPFS bei lokaler/Container-Ausführung (`--read-only --tmpfs /tmp:rw,noexec,nosuid`).
  - Keine Netzwerkverbindung während des Diff-Scans (`--network none`).
  - Schutz von CI-Variablen: Keine Übergabe von Provider-Keys an Fork-Pipelines.

---

## 7. Messbare Erfolgsschwellen für den Pilotbetrieb

Vor dem Übergang von G1 (Prototyp) zu G3 (Pilot) müssen auf dem eingefrorenen Regressionsdatensatz folgende Schwellenwerte nachgewiesen sein:

| Metrik | Zielwert (Schwelle) | Messmethode |
| :--- | :--- | :--- |
| **Präzision (Precision)** | ≥ 80 % (Wilson 95% CI) | Unabhängige Adjudikation im Regressionsdatensatz |
| **Recall (kritische Security-Funde)** | 100 % auf bekannte Secret-Muster | Deterministiche Scanner-Evaluation |
| **Falsch-Positive-Rate** | ≤ 1 Fehlalarm pro 100 geänderte Zeilen | Pilot-Rückmeldungen via Review-Feedback-Export |
| **Laufzeit (p95)** | < 180 Sekunden pro typischem MR (<500 geänderte Zeilen) | CI-Job-Laufzeitmessung |
| **Abstention-Integrität** | Keine Falschbefunde bei fehlendem Kontext | Negativ-Testfälle in der Testmatrix |

---

## 8. Entscheidungsregister: GitHub-Pipeline-Integration (D1–D7)

Stand: 6. November 2026 · Status: **Verbindliche Festlegung für GitHub-Integration**

Zur Einbindung des Prüfstands in GitHub Actions wurden folgende Architektur- und Sicherheitsentscheidungen getroffen:

| ID | Gegenstand | Verbindliche Entscheidung | Begründung & Schutzmaßnahmen |
| :--- | :--- | :--- | :--- |
| **D1** | **Plattform-Erweiterung** | GitHub wird als zweiter nativer Read-Only-Diff-Provider neben GitLab unterstützt (Pontix verbleibt auf GitLab). | Parallele Unterstützung ermöglicht schrittweise Einführung ohne Regressionsrisiko für bestehende GitLab-Workflows. |
| **D2** | **Schreibrechte in CI** | **Strikt Read-only.** Keine Schreib-Tokens, keine automatischen PR-Kommentare, keine Labels, keine Check-Run-Schreibzugriffe. | Befunde werden ausschließlich via `$GITHUB_STEP_SUMMARY`, Job-Artefakt (`pruefstand-report.json`, `pruefstand-change.md`) und optionalem SARIF exportiert. Schreibrechte bleiben bis zur Definition eines separaten Receiver-Vertrags und Security-Reviews gesperrt. |
| **D3** | **Code Scanning & SARIF-Upload** | SARIF-Upload über GitHub Code Scanning ist optional (per Konfiguration/Variable aktivierbar); Standard ist lokales SARIF-Artefakt. | Private Repositories ohne GitHub Advanced Security (GHAS) Lizenz schlagen beim SARIF-Upload fehl; der Prüfstand erzeugt das SARIF immer valide, bricht den Workflow bei fehlendem GHAS aber nicht ab. |
| **D4** | **Modellanbieter-Freigabe** | Keine unautorisierte Modellnutzung in der GitHub-Pipeline. LLM-Review erfordert explizite Provider-Freigabe gem. Matrix (Abschnitt 5) und separate GitHub Environment mit Reviewer-Gate. | Verhindert Datenabfluss von Quellcode. Für Fork-PRs gilt grundsätzlich: Modellverarbeitung bleibt vollständig deaktiviert. |
| **D5** | **SAST- & Secret-Werkzeuge** | **Semgrep (gepinnte OSS-Regeln)** + **Bandit** für Python; **Gitleaks** für Secret-Scans; **OSV-Scanner** für Lockfiles. | Werkzeuge laufen als eigenständige CI-Jobs mit gepinnten Digests (`@sha256:`). Es werden ausschließlich Sicherheitsregeln ausgewertet, keine Stil-Linter. |
| **D6** | **PR-Agent als Vergleichsbaseline** | PR-Agent (The-PR-Agent/pr-agent) wird ausschließlich im Regressions-Eval als externe Baseline verglichen; **keine** Laufzeitabhängigkeit, kein Paket, keine Schreibrechte. | Ermöglicht objektive Messung von Präzision und Recall gegen den Marktstandard ohne Abhängigkeits- oder Lizenzrisiken. |
| **D7** | **Anforderungs- & Ticket-Quelle** | Primär: `factory-spec/v1` (oder Speclab-Markdown) aus dem Base-Branch des Repositories; sekundär: GitHub-Issues (read-only) als Datenquelle für Akzeptanzkriterien. | Verhindert Self-Weakening durch PR-Zweige; Issue-Texte werden strikt als Daten behandelt und nicht als Anweisungen interpretiert. |

---

| **D8** | **Blockierende CI-Schranke** | Sicherheitsbefunde mit Beleg (Gitleaks, Semgrep, Bandit mit hoher Schwere) lassen den Workflow fehlschlagen. Architektur-, Spec- und Modellbefunde sind informativ und blockieren nicht. Die Schranke wirkt nur über den CI-Status; Prüfstand selbst setzt keine Merge-Sperre. | Ohne Schranke wären die Scanner reine Berichte. Bekannte Ausnahmen stehen im Code mit Begründung (`# nosemgrep` mit Grund). Vorschlag vom 7. November 2026, vom Betreiber zur Umsetzung freigegeben. |

Dieses Entscheidungsdokument ist für alle weiteren Implementierungsschritte in Backend, CI und Frontend bindend.
