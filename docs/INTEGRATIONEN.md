# Integrationen

Alle Integrationen sind standardmäßig **aus** und werden nur über
Umgebungsvariablen aktiviert. Tokens gehören nie in Kommandozeilenargumente,
TOML-Dateien oder Berichte; in CI nur geschützte, maskierte Variablen und
isolierte, kurzlebige Runner verwenden.

## GitLab (nur lesend)

| Variable | Bedeutung |
| --- | --- |
| `PRUEFSTAND_GITLAB_URL` | Basis-URL der Instanz (HTTPS; HTTP nur für Loopback) |
| `PRUEFSTAND_GITLAB_PROJECT` | Projektpfad, z. B. `gruppe/projekt` |
| `PRUEFSTAND_GITLAB_MR_IID` | MR-Nummer |
| `PRUEFSTAND_GITLAB_TOKEN` | read-only Token; alternativ `CI_JOB_TOKEN` |

Der Adapter ruft nur die MR-Metadaten und MR-Diffs ab, prüft den Head-SHA vor
und nach dem Abruf, begrenzt Größe (5 MB) und Seiten (20), folgt keinen
Weiterleitungen und gibt in Fehlern keine URLs, Header oder Antwortinhalte aus.
`--mr_url` wird nur akzeptiert, wenn die URL mit `PRUEFSTAND_GITLAB_URL`
beginnt – ein Token geht nie an einen Host aus der Eingabe.

Bestandsschnittstelle aus v0.3: `python -m pruefstand.integrated_cli --output bericht.json`.

## GitHub (nur lesend)

| Variable | Bedeutung |
| --- | --- |
| `GITHUB_TOKEN` | read-only Installations-Token (Standard in GitHub Actions) |
| `GITHUB_REPOSITORY` | Repository im Format `owner/repo` |
| `GITHUB_REF` | Ref des PRs (z. B. `refs/pull/12/merge`) |
| `GITHUB_API_URL` | Basis-URL der API (Standard: `https://api.github.com`) |

Der GitHub-Provider ruft Pull-Request-Metadaten und Diffs rein lesend über die GitHub-REST-API ab.
Tokens werden ausschließlich aus der Umgebung `GITHUB_TOKEN` bezogen und niemals in Befehlszeilenargumenten
oder Fehlermeldungen exponiert. Vor und nach dem Diff-Abruf wird der `head.sha` auf Konsistenz geprüft.

CLI-Aufruf:
```bash
python -m pruefstand.agent_cli --source github --github-repo owner/repo --github-pr 12 review
```

### GitHub Actions Workflow (`.github/workflows/pruefstand.yml`)

- **Sicherheitsmodell**: Ausführung unter `pull_request` (kein `pull_request_target`), mit minimalen Leserechten (`permissions: contents: read`).
- **Konfigurations-Isolation**: `.pruefstand.toml` wird aus dem Zielzweig (`origin/${{ github.base_ref }}`) geladen, um Manipulationen durch nicht autorisierte PRs auszuschließen.
- **Artefakte**: Determinister Diff-Scan erzeugt SARIF 2.1.0 (`pruefstand.sarif`) und JSON (`pruefstand-scan.json`). Der Review-Bericht wird in `$GITHUB_STEP_SUMMARY` geschrieben und als Artefakt mit 14 Tagen Retention gespeichert.
- **Aktions-Pins**: Alle Aktionen sind über ihren vollständigen 40-Zeichen-Commit-SHA gepinnt.
- **Pilot-Stand**: Vollständige Läufe auf echten PRs (Dependabot, Architektur-PR, Wegwerf-Probe) sind belegt; die blockierende Semgrep-Schranke wurde mit einem Fund geprüft. Fork-PR, synthetisches Secret über Gitleaks und Diff-Limit sind noch nicht gelaufen. Details: `docs/superpowers/plans/2026-11-06-github-pipeline-integration-pilot.md`.
- **Schranken**: Sicherheitsbefunde mit Beleg lassen den Job fehlschlagen (Entscheidung D8 in `MVP_DECISION.md`). Architektur-, Spec- und Modellbefunde sind informativ.
- **Keine Pfadfilter**: Der Workflow läuft für jeden PR gegen `main`, auch für reine Doku-Änderungen. Sonst würde der Secret-Scan Schlüssel in Markdown-Dateien übersehen.
- **Architektur-Regeln**: nur `architecture.toml` aus dem Base-Branch. Fehlt die Datei, gibt es keine Regeln und der Bericht sagt das. Es gibt keinen Ersatz durch andere Dateien.
- **Spec-Quelle**: `factory-spec.md` (SpecLab-Export) aus dem Base-Branch, sonst `factory-spec.json`. Fehlt beides, steht ein Hinweis im Bericht.
- **Change-Dokument**: Der Schritt `pruefstand.change_cli` fasst Diff, Scan, Architektur und Spec-Abgleich zusammen. Nicht lesbare Pflichteingaben brechen den Lauf ab. Nicht geprüfte Dateien und fehlende Teilprüfungen stehen im Dokument.
- **Akzeptanzkriterien-Belege**: Der Abgleich sucht in den geänderten Dateien und in allen Tests des Checkouts. Ein Beleg in einem unveränderten Test ist als solcher gekennzeichnet. „belegt“ heißt: Die ID kommt im Test vor, nicht dass der Test das Kriterium prüft.

### Wiederverwendbare GitHub Action (`action.yml` & Marketplace)

Das Repository enthält eine standardkonforme GitHub-Action-Definition (`action.yml`) mit Composite Run und Branding (`shield`, `blue`):
- **Einsatz**: Kann von jedem GitHub-Projekt mit `uses: Arnold1307/Pruefstand@<commit>` (ein Versions-Tag fehlt noch) eingebunden werden.
- **Marketplace-Veröffentlichung**: Durch Hinterlegung von `action.yml` erkennt GitHub das Repository als Action. Bei der Release-Erstellung kann die Checkbox „Publish this Action to the GitHub Marketplace“ aktiviert werden, woraufhin die Schaltfläche „View on Marketplace“ aktiv wird.
- **Runner**: `src/pruefstand/action_runner.py` steuert Scan, SARIF-Erzeugung, Architekturcheck, Kriterienabgleich, Gate-Entscheidung und `$GITHUB_STEP_SUMMARY` deterministisch über die Python-Standardbibliothek.
- **Architekturcheck im CI-Workflow**: Job `review` ruft `python -m pruefstand.arch_cli` auf. Basis sind die Regeln und der Base-Tree aus `git archive origin/<base>`; der PR-Stand ist der Checkout. Befunde sind informativ (keine Sicherheitskategorie, blockieren nicht). Der Lauf endet mit Exit 2, wenn Regeln oder Dateiliste nicht lesbar sind.

## Modellanbieter

Benötigt **alle** Variablen; fehlt eine, bricht die CLI mit Exit-Code 2 ab:

| Variable | Bedeutung |
| --- | --- |
| `PRUEFSTAND_LLM_ENABLED=true` | Modellverarbeitung einschalten |
| `PRUEFSTAND_LLM_ALLOW_SOURCE=true` | Übertragung von Quellcode ausdrücklich freigeben |
| `PRUEFSTAND_LLM_BASE_URL` | OpenAI-kompatibler Endpunkt (HTTPS; HTTP nur für Loopback) |
| `PRUEFSTAND_LLM_MODEL` | Modellname bzw. Slug |
| `PRUEFSTAND_LLM_API_KEY` | Schlüssel |

Ein Aufruf pro Anfrage, JSON-Modus, keine Tools, keine automatischen
Wiederholungen, keine Protokollierung von Prompts oder Antworten. Nur einen für
die Quelltexte freigegebenen Anbieter konfigurieren (Provider-Matrix in
[`MVP_DECISION.md`](../MVP_DECISION.md)).

| Anbieter | `PRUEFSTAND_LLM_BASE_URL` | Hinweise |
| --- | --- | --- |
| OpenAI | `https://api.openai.com/v1` | `temperature=0` wird gesendet |
| OpenRouter | `https://openrouter.ai/api/v1` | siehe unten |
| Lokaler Server (LM Studio, Ollama, …) | z. B. `http://localhost:1234/v1` | Daten bleiben auf dem Rechner |

### OpenRouter

Für `openrouter.ai` ergänzt der Handler automatisch:

- `provider.require_parameters=true` – nur Anbieter, die alle Parameter
  unterstützen; der JSON-Modus wird nicht still verworfen.
- `provider.data_collection="deny"` – nur Anbieter, die Daten weder speichern
  noch zum Training nutzen.
- mit `PRUEFSTAND_LLM_OPENROUTER_ZDR=true` zusätzlich `provider.zdr=true` –
  nur Zero-Data-Retention-Endpunkte.

`temperature` wird dort nicht gesendet, weil sonst Modelle ohne
Sampling-Parameter ausgeschlossen würden; Reproduzierbarkeit über
`--record`/`--replay`. Fehlerobjekte in HTTP-200-Antworten und abgeschnittene
Antworten (`finish_reason=length`) werden abgelehnt, ohne Fremdtext auszugeben.
OpenRouter ist ein zusätzlicher Auftragsverarbeiter und muss wie jeder Anbieter
freigegeben sein, bevor echter Quellcode übertragen wird.

**Smoke-Test mit synthetischen Daten:**

```powershell
setx OPENROUTER_API_KEY "<schlüssel>"     # einmalig, in eigenem Terminal; danach neues Terminal
.\scripts\openrouter-smoke.ps1 -Model "<anbieter>/<modell>" [-Zdr]
```

Das Skript führt `review`, `describe`, `improve` und `compliance` auf
`examples/smoke/payment-change.diff` und ausgewählten `eval/cases/` im
gepinnten Container aus, übergibt den Schlüssel nur per Variablenname an
Docker und schreibt Markdown-Ergebnisse sowie `model.jsonl` nach
`%TEMP%\pruefstand-openrouter-smoke`. Der Fall `quoted-credential` prüft, dass
das Secret-Gate den Modellaufruf verhindert.

## Team-Kontext

Wird nur geladen, wenn ein Modell genutzt wird, und vor der Übertragung auf
Secrets geprüft (Gesamtgrenze 100 000 Zeichen).

| Quelle | Variablen | Zugriff |
| --- | --- | --- |
| Code-Wiki (lokal, `wiki/`) | `PRUEFSTAND_WIKI_DIR` | Markdown-Dateien, keine Symlinks |
| Company Skill Platform | `PRUEFSTAND_SKILL_PLATFORM_URL`, `PRUEFSTAND_SKILL_PLATFORM_TOKEN` | nur `/api/skills/search` |
| company-mcp | `PRUEFSTAND_COMPANY_MCP_URL`, `PRUEFSTAND_COMPANY_MCP_TOKEN` | nur `skill_search` und `load_skill` |

Für beide HTTP-Kontextquellen muss `PRUEFSTAND_CONTEXT_ALLOWED_HOSTS` eine
kommagetrennte Liste exakter Hostnamen enthalten (ohne Schema/Port), z. B.
`skills.example,mcp.example`. Nicht öffentliche IP-Adressen und lokale Hostnamen
werden abgewiesen; Redirects werden nicht verfolgt und Antworten sind auf 5 MB
begrenzt. HTTP-403- und Timeout-Fehler werden als Integrationsfehler gemeldet;
Zugangsdaten und Antwortinhalte werden dabei nicht ausgegeben. Die Allowlist ist eine administrative Vertrauensgrenze und ersetzt keine Netzsegmentierung.

## company-brain (Merge-Request-Review)

Wenn `COMPANY_BRAIN_URL` und `COMPANY_BRAIN_TOKEN` gesetzt sind (sonst bleibt die Integration aus), prüft Prüfstand den Unified Diff fail-closed gegen `POST /api/reviews/merge-request` mit dem Header `X-Company-Brain-Token`:

| Variable | Bedeutung |
| --- | --- |
| `COMPANY_BRAIN_URL` | Basis-URL von company-brain (HTTPS; Klartext-HTTP nur für Loopback `localhost`/`127.0.0.1`/`::1`) |
| `COMPANY_BRAIN_TOKEN` | Dienst-Token für `X-Company-Brain-Token` (nie in CLI-Argumenten oder Berichten) |
| `COMPANY_BRAIN_SPEC_REFS` | optionale kommagetrennte Spec-Pfade für `action_runner` |
| `COMPANY_BRAIN_TIMEOUT_SECONDS` | HTTP-Timeout in Sekunden (Standard: `30`) |

Sicherheits- und Vertragsregeln (`pruefstand.brain_review`):
- **Lokaler Fail-Closed-Guard vor jedem HTTP-Aufruf**: leere Diffs (`DIFF_REQUIRED`), Diffs über 200 000 Zeichen (`DIFF_TOO_LARGE`) und Diffs/Metadaten mit Secret-Mustern inkl. GitLab-PATs (`SECRET`) werden sofort abgewiesen, ohne Daten zu übertragen.
- **Kein Redirect-Token-Leak**: `_NoRedirect` folgt keinen 3xx-Weiterleitungen; Link-Local-Adressen und Userinfo in der URL werden abgewiesen; Tokens werden aus Fehlern entfernt.
- **Standalone-CLI**: `python -m pruefstand.brain_review --diff-file changes.diff --project gruppe/projekt --output decision.json --findings-output report.json` (Exit `0` = `ok: true`, Exit `2` = blockiert, Exit `3` = Konfigurations-/Eingabefehler).
- **Opt-in in `integrated_cli` und `action_runner`**: Sind beide Variablen gesetzt, fließen `brain_reasons_to_findings` als Schema-v2-Befunde (`rule_id = COMPANY-BRAIN-<CODE>`) in den Bericht ein; bei `ok: false` setzt `action_runner` `gate-passed=false` und bricht fail-closed ab.

## Ereignis `review.completed` (sdlc-event/v1)

Nach jedem Review schreibt `pruefstand.handoff_cli` ein Ereignis `review.completed`
im Umschlag `sdlc-contracts/schemas/sdlc-event-v1.schema.json`. Der Payload enthält
Projekt, Commit, Regelversion, Gesamtzahl der Befunde, die Zähler je Schwere und
`report_sha256` (SHA-256 des normalisierten Berichts). Befundtexte stehen nicht darin.

Verknüpfung mit Aufgabe und Merge: `pruefstand.handoff_cli` nimmt dafür `--task-id` (wird zu `task_ref`) und `--merge-commit` (wird zu `merge_commit`). Die CI setzt beide Werte; `--merge-commit` akzeptiert 7 bis 64 Kleinbuchstaben-Hex-Zeichen, sonst bricht die CLI mit Exit-Code 2 ab, ohne etwas zu schreiben. Der Wert wird nie aus git im Code abgeleitet. Fehlt ein Wert, fehlt das Feld im Payload. Ohne `--merge-commit` ordnet der Nachweis die Prüfung keinem Merge zu; die `handoff_id` ändert sich nur, wenn ein Merge-Commit angegeben ist. Beispiel:

```bash
python -m pruefstand.handoff_cli bericht.json --output handoff.json \
  --task-id AUF-123 --merge-commit 3f9c2ab
```

| Variable | Bedeutung |
| --- | --- |
| `PRUEFSTAND_EVENTS_URL` | Basis-URL von company-mcp. `/api/v1/events` wird angehängt, falls der Pfad fehlt. Klartext-HTTP nur für localhost, 127.0.0.1 und ::1. Ohne Wert wird nichts gesendet. |
| `PRUEFSTAND_EVENTS_TOKEN` | Wert für den Header `X-Company-Mcp-Token` |
| `PRUEFSTAND_TENANT_ID` | Wert für den Header `X-SDLC-Tenant-Id` |

Verhalten:

- URL, Token und Tenant gesetzt, Antwort 2xx: gesendet, keine Datei.
- Keine URL: keine Übertragung. Das Ereignis wird als `out/events/<event_id>.json` relativ zum Arbeitsverzeichnis geschrieben.
- URL gesetzt, aber Token oder Tenant fehlt oder die URL ist ungültig: Datei wird geschrieben, der Fehler wird protokolliert. `handoff_cli` endet mit Exit 2.
- URL, Token und Tenant gesetzt, aber der Versand schlägt dreimal fehl (HTTP-Fehlerstatus, Verbindungsfehler, Timeout nach 5 s je Versuch): Datei wird geschrieben, der Fehler wird protokolliert. `handoff_cli` endet mit Exit 2, damit die CI-Stufe fehlschlägt.

In allen Fällen läuft die Prüfung unverändert weiter; Tokens werden nicht protokolliert.
Vor jedem Lauf sendet `handoff_cli` alle Dateien aus `out/events/` erneut (älteste zuerst), mit je drei Versuchen. Zugestellte Dateien werden gelöscht; nicht zustellbare bleiben liegen und werden im nächsten Lauf erneut versucht. Die Anzahl offener Dateien wird auf stderr gemeldet. Die Nachlieferung funktioniert nur, wenn `out/events/` zwischen den Läufen erhalten bleibt (z. B. als Cache oder Artefakt der CI).

## Release-Nachweis (ReleaseProof)

`pruefstand.release_evidence` schreibt je Merge-Commit einen `review_report` nach `sdlc-evidence/v1`. Die Datei geht
unverändert an `releaseproof release --reviews`.

| Weg | Befehl |
| --- | --- |
| Automatisch bei `push` | Action-Eingabe `reviews-output: reviews.json` |
| Aus einem vorhandenen Bericht | `pruefstand-release-evidence add --report r.json --merge-commit <SHA> --spec spec.md --reviews reviews.json` |
| Mehrere Merges je Release | `pruefstand-release-evidence collect --output reviews.json a.json b.json` |

- Enthalten sind Prüfsumme (dieselbe wie `report_sha256` im Ereignis `review.completed`), Befundzahlen und
  Kriterien. Befundtexte und Quellcode fehlen. Für `info`-Befunde hat der Vertrag kein Feld.
- `covered` heißt: Eine Testdatei nennt `SPEC-21#AK-1`. Nur IDs der Form `AK-<Zahl>` passen in den Vertrag.
- Ein vorhandener, abweichender Eintrag wird nie überschrieben (Exit 2).
- Scheitert eine angeforderte Prüfung, entsteht kein Eintrag. Die Lücke bleibt in ReleaseProof sichtbar.
- `add` warnt, wenn der Bericht einen anderen Commit prüfte als den Merge, etwa bei Squash-Merges.

## Rückkanal und Feedback

- `python -m pruefstand.handoff_cli bericht.json --output handoff.json` verpackt
  einen Bericht im Vertrag `sdlc-contracts/schemas/agent-handoff.schema.json`
  (menschlicher Review erforderlich). Das Artefakt wird ohne Zustellungsoptionen
  nicht versendet. Der ACTOR-Empfänger `POST /api/v1/work/agent-handoff` mit Header
  `X-Actor-Handoff-Token` ist im Quellcode des Geschwister-Repos ACTOR abgeglichen
  (Stand 6. Dezember 2026). Ein Live-Test gegen eine Staging-Instanz steht aus;
  bis dahin gilt die Zustellung als nicht produktiv freigegeben.
  Ist `--deliver-url`, `--actor-url` oder `PRUEFSTAND_ACTOR_URL` gesetzt und
  das Dienst-Token vorhanden, geht dasselbe Artefakt per POST hinaus;
  `handoff_id` bleibt bei gleichen Eingaben stabil. `--expected-head-sha` lehnt abweichende Commits vor dem HTTP-Aufruf
  ab. Vorübergehende Fehler werden höchstens `--max-attempts` Mal versucht
  (Abstand 0,2 s, dann 0,5 s); danach schreibt die CLI `<dateiname>.dead-letter.json`.
  `PRUEFSTAND_ACTOR_TOKEN` wird nur als Header `X-Actor-Handoff-Token` gesendet
  und nicht in Fehlermeldungen ausgegeben.

`deliver_handoff` prüft `expected_head_sha` zuerst. Ein abweichender SHA setzt
`delivery.status` auf `rejected` und `delivery.reason` auf `commit_sha_mismatch`,
auch wenn das Token fehlt. Danach lehnt ein fehlendes, leeres oder nur aus
Leerzeichen bestehendes Token mit dem Grund `missing_actor_token` ab. In beiden
Fällen gibt es keinen HTTP-Aufruf, keinen Retry und keine Dead-Letter-Datei.
Ein explizites `token=""` liest `PRUEFSTAND_ACTOR_TOKEN` nicht; ein weggelassenes
Argument liest die Variable. Nur ein nicht-leerer Wert geht als Header
`X-Actor-Handoff-Token` hinaus. Ohne `--deliver-url` bleibt das Artefakt
`prepared`. Die CLI beendet eine Ablehnung mit Exit-Code 2. Eine
Dead-Letter-Datei entsteht nur bei Status `dead_letter`.

- `python -m pruefstand.proposal_cli` erstellt Regelvorschläge aus Befunden, die
  in mehreren Projekten auftreten – nur als Entwurf, keine Veröffentlichung.
- Die Review-Oberfläche exportiert menschliche Entscheidungen;
  `python -m pruefstand.feedback_cli feedback.json` prüft den Export gegen
  `sdlc-contracts/schemas/review-feedback.schema.json`, ohne ihn zu übertragen.

Bedrohungen und Kontrollen: [`THREAT_MODEL.md`](../THREAT_MODEL.md).
