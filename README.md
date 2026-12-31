# Prüfstand – KI-Review-Pipeline für Merge Requests

**Lokale Testdaten:** Die Report-Webansicht ist offline und hat keine Nutzerkonten
oder Login-Seite. Synthetische Review-Eingaben liegen unter
[`examples/smoke/`](examples/smoke/) und [`tests/`](tests/); eine authentifizierte
Aufnahme ist daher nicht vorgesehen. [Details und Screenshot](docs/local-demo.md).

Prüfstand ist ein **read-only Version 1.0.0** für KI-gestützte Reviews von
GitLab-Merge-Requests. Er orientiert sich am Befehlsmodell von
[PR-Agent](https://github.com/The-PR-Agent/pr-agent) (`review`, `describe`,
`improve`, `ask`, …), ist aber auf einen strengen Sicherheitsrahmen ausgelegt:

- **Nur lesen:** Prüfstand schreibt nie in GitLab – keine MR-Kommentare, keine
  Labels, keine Commits. Ergebnisse sind Markdown- oder JSON-Artefakte.
- **Erst deterministisch, dann Modell:** Ein lokaler Secret-Scan läuft immer
  zuerst. Ein Modell wird nur nach doppelter ausdrücklicher Freigabe genutzt,
  und nie, wenn Diff, MR-Text oder Team-Kontext mögliche Secrets enthalten.
- **Befunde brauchen Belege:** Jeder Modellbefund muss auf eine hinzugefügte
  Diff-Zeile zeigen; alles andere wird verworfen.
- **Nur Python-Standardbibliothek** (≥ 3.12), keine Abhängigkeiten.

> Status: Technikprototyp. Die Adapter für GitLab, Modelle und Team-Kontext sind
> implementiert und getestet, aber noch **nicht gegen Live-Dienste validiert**.
> Die Prüfung selbst ist kein Merge-Gate. Der CI-Workflow lässt den Job bei Secret- und SAST-Befunden mit Beleg fehlschlagen (Entscheidung D8 in [`MVP_DECISION.md`](MVP_DECISION.md)). Keine Produktionsfreigabe. Details: [`ROADMAP.md`](ROADMAP.md).

## Einstieg und Übersicht

Neue Mitwirkende: [INTRODUCTION.md](INTRODUCTION.md). Das Diagramm zeigt, wie
der lokale Runner und die statische Web-Ansicht zusammenarbeiten:
[Architekturübersicht](docs/overview.svg).

![Lokale Prüfstand-Weboberfläche mit einem geladenen Review-Bericht; sie arbeitet offline und kommuniziert nicht mit einem Backend.](docs/screenshots/ui.png)

*Lokale Web-Ansicht: Bericht wird im Browser geladen; die Analyse selbst läuft
im CLI-/Action-/CI-Runner.*

## Schnellstart

Ohne lokales Python, im gepinnten CI-Image (Projekt read-only, ohne Netzwerk):

```powershell
docker run --rm --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=256m `
  -v "${PWD}:/workspace:ro" -w /workspace -e TMPDIR=/tmp -e PYTHONPATH=src -e PYTHONDONTWRITEBYTECODE=1 `
  python@sha256:b658b05ce9c4eb97ec6fc19424818a1f31993659c2b505a532f470e83807815d `
  python -m pruefstand.agent_cli --diff examples/smoke/payment-change.diff --project demo/app --commit abcdef0 review
```

Mit lokalem Python 3.12+:

```powershell
$env:PYTHONPATH = "src"
python -m pruefstand.agent_cli help
python -m pruefstand.agent_cli --diff changes.diff --project gruppe/projekt --commit abcdef0 review
python -m pruefstand.agent_cli --local --base origin/main describe
python -m pruefstand.agent_cli --local --checklist examples/compliance-checklist.toml compliance
```

Die Einstiegspunkte sind in `pyproject.toml` hinterlegt (`pruefstand-agent`,
`pruefstand-scan`, `pruefstand-action`, …) und per `pip install` getestet.

## GitHub Action in 5 Minuten

**Wofür:** Vor dem Merge beantwortet Prüfstand drei Fragen: Steht ein Secret in den neuen
Zeilen? Hat jedes Akzeptanzkriterium einen Test, der es nennt? Was wurde *nicht* geprüft?

```yaml
# .github/workflows/pruefstand.yml
name: Prüfstand
on:
  pull_request:
  push: { branches: [main] }
permissions: { contents: read }
jobs:
  pruefstand:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with: { fetch-depth: 0 }                  # nötig: sonst fehlt der Vergleichsstand
      - uses: Arnold1307/Pruefstand@main          # für den Betrieb auf einen Commit festlegen
        with:
          spec-path: docs/factory-spec.md         # optional: Markdown-Export aus SpecLab
          fail-on-findings: true
          reviews-output: reviews.json            # optional: Eintrag für ReleaseProof, nur bei push
      - uses: actions/upload-artifact@v7
        if: always()
        with:
          name: pruefstand-${{ github.sha }}
          path: |
            pruefstand-report.json
            reviews.json
```

Ohne `spec-path` läuft nur die Secret-Prüfung. Das steht dann so im Bericht.

| Ergebnis | Exit-Code | `gate-passed` |
| --- | --- | --- |
| Geprüft, nichts Blockierendes | 0 | `true` |
| Blockierender Befund oder angeforderte Prüfung nicht möglich | 1 mit `fail-on-findings`, sonst 0 | `false` |
| Gar nicht geprüft, z. B. flacher Checkout | immer 2 | `false` |

**Tests zuordnen:** Den Verweis `SPEC-21#AK-1` in Testname oder Kommentar schreiben. Erkannt werden
Testdateien in Python, Java, Kotlin, TypeScript/JavaScript, Go, C#, Dart und weiteren Sprachen.
`AK-1` ohne Spec erscheint als „ohne Spec-Bezug“ und zählt nicht für den Release-Nachweis.
Mit `block-on-critical-criteria: true` stoppt ein kritisches Kriterium ohne Test das Gate.

**Grenzen:** Ein Verweis zeigt, dass ein Test das Kriterium nennt, nicht, dass er es prüft. Bei `push`
wird der Unterschied zwischen vorherigem und neuem Stand geprüft. Ein Secret, das ein Commit einfügt und ein
späterer im selben Push wieder entfernt, fällt dabei nicht auf, steht aber in der Historie.

**Maßstab:** Im Pull Request gelten Spec und Architekturregeln aus dem Ziel-Branch. Fehlt die Datei dort, gilt
die neue Fassung aus dem Pull Request, und der Bericht nennt das. Nach einem Force-Push fehlt oft der vorherige
Stand; dann meldet die Action „nicht geprüft“ (Exit 2).

### Weiter zum Release-Nachweis

```bash
pruefstand-release-evidence collect --output reviews.json artefakte/*/reviews.json
releaseproof release --id v1.2.0 --from v1.1.0 --env production --reviews reviews.json --out nachweis
```

Damit schließt ReleaseProof für diese Merges die Lücke `MERGE_WITHOUT_REVIEW_REPORT`. Details:
[`docs/INTEGRATIONEN.md`](docs/INTEGRATIONEN.md#release-nachweis-releaseproof).

## Befehle

| Befehl | Ohne Modell | Mit freigegebenem Modell |
| --- | --- | --- |
| `review` | Secret-Funde, Aufwand 1–5 nach Diffgröße, Test-Hinweis | zusätzlich Zusammenfassung, Test-/Sicherheitseinschätzung, belegte Befunde (schema-v2-Bericht) |
| `describe` | Typ-/Label-Vorschlag, Datei-Walkthrough mit +/- | Titelvorschlag, Zusammenfassung, Satz je Datei |
| `improve` | – | Code-Vorschläge zu hinzugefügten Zeilen, per Self-Reflection bewertet (0–10) |
| `ask "<Frage>"` | – | Antwort nur aus Diff und Kontext |
| `update_changelog` | MR-Titel als Entwurf | Keep-a-Changelog-Entwurf |
| `compliance` | Regex-Regeln der Team-Checkliste | Status je Regel: erfüllt / verletzt / nicht prüfbar |
| `help` | Befehlsübersicht | – |

Quellen: `--diff <datei>` (lokaler Diff), `--local` (eigener Git-Checkout,
`<base>...HEAD`), `--mr_url <url>` oder Umgebungsvariablen (GitLab, read-only).
Ausgabe: Markdown (Standard) oder `--format json`; `--output <datei>` schreibt
in eine Datei; `--fail-on-findings` liefert Exit-Code 1 bei Befunden
(`review`, `compliance`). Exit-Code 2 bedeutet ungültige Eingabe oder Konfiguration.

Vollständige Referenz – Konfiguration, Prompts, Diff-Kompression, Gates,
Record/Replay: **[`docs/AGENT.md`](docs/AGENT.md)**.

## Modell anbinden

Standardmäßig ist jede Modellverarbeitung aus. Für einen OpenAI-kompatiblen
Endpunkt (OpenAI, OpenRouter, lokale Server wie LM Studio) müssen **alle**
folgenden Variablen gesetzt sein – nie als Kommandozeilenargument oder in TOML:

```text
PRUEFSTAND_LLM_ENABLED=true
PRUEFSTAND_LLM_ALLOW_SOURCE=true          # Freigabe der Quellcode-Übertragung
PRUEFSTAND_LLM_BASE_URL=https://openrouter.ai/api/v1
PRUEFSTAND_LLM_MODEL=<anbieter/modell>
PRUEFSTAND_LLM_API_KEY=<schlüssel>
```

Nur für Quelltext freigegebene Anbieter verwenden. Für einen ersten Test mit
ausschließlich synthetischen Daten: `scripts/openrouter-smoke.ps1 -Model <slug>`.
Anbieter-Details, GitLab, Team-Kontext und Rückkanal:
**[`docs/INTEGRATIONEN.md`](docs/INTEGRATIONEN.md)**.

## Weitere Werkzeuge

| Befehl | Zweck |
| --- | --- |
| `python -m pruefstand.scan_cli` | Secret-Heuristik auf hinzugefügten Diff-Zeilen → schema-v2-Bericht |
| `python -m pruefstand.cli` | Bericht gegen den Vertrag prüfen und normalisieren |
| `python -m pruefstand.eval_cli` | Smoke-Eval (10 synthetische Fälle, Precision/Recall) |
| `python -m pruefstand.regression_run_cli` / `regression_eval` | gelabelte Regressionsevals erzeugen und bewerten, auch mit `--engine agent` |
| `python -m pruefstand.integrated_cli` | v0.3-Prüfweg für ein konfiguriertes MR (inkl. optionalem company-brain-Review) |
| `python -m pruefstand.brain_review` | eigenständige Spec-Konformitätsprüfung gegen `company-brain` (`POST /api/reviews/merge-request`) |
| `python -m pruefstand.handoff_cli` | Bericht als Agenten-Übergabeartefakt verpacken (keine Zustellung) |
| `python -m pruefstand.release_evidence` | Review-Einträge für ReleaseProof erzeugen und zusammenführen |
| `python -m pruefstand.feedback_cli` | Feedback-Export der Review-Oberfläche prüfen |
| `python -m pruefstand.proposal_cli` | Regelvorschläge aus wiederkehrenden Befunden (nur Entwurf) |
| `python -m pruefstand.security_cli` | CycloneDX-SBOM aus den Projektmetadaten |
| `web/index.html` | lokale Review-Oberfläche ohne Netzwerkzugriff; lädt Berichte und `review`-JSON |

Berichtsvertrag und Schema-Migration: [`docs/BERICHTSVERTRAG.md`](docs/BERICHTSVERTRAG.md).

### Ereignis `review.completed`

Nach jedem Review, den `pruefstand.handoff_cli` verarbeitet, entsteht das Ereignis `review.completed` (Umschlag sdlc-event/v1). Es wird an company-mcp gesendet, wenn `PRUEFSTAND_EVENTS_URL`, `PRUEFSTAND_EVENTS_TOKEN` und `PRUEFSTAND_TENANT_ID` gesetzt sind. Sonst oder bei einem Fehler landet es als Datei in `out/events/<event_id>.json`. Die Prüfung läuft in beiden Fällen weiter. Payload, Variablen und Verhalten stehen in [`docs/INTEGRATIONEN.md`](docs/INTEGRATIONEN.md).

## GitLab CI

`.gitlab-ci.yml` führt Tests und Smoke-Eval auf Python 3.12.15 und 3.15.1 aus
(Images per Digest gepinnt), erzeugt eine SBOM, bindet GitLab-SAST und
Dependency-Scanning ein und legt im MR-Job den Secret-Scan-Bericht sowie
`pruefstand-review.md` und `pruefstand-describe.md` als Artefakte ab. Die
`.pruefstand.toml` des MR wird dort ignoriert. Die Pipeline ist noch nicht in
einer Live-GitLab-Instanz validiert.

**Jobs führen Code aus dem MR-Checkout aus:** nur isolierte, kurzlebige,
unprivilegierte Runner verwenden; geschützte Variablen für Fork-Pipelines
deaktivieren; Job-Token-Rechte einschränken; untrusted MRs keine
Modell-Schlüssel geben.

## Entwicklung

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v   # 408 Tests (Stand 23. Dezember 2026), inkl. Frontend-Verträge
python -m pruefstand.eval_cli
```

Ohne lokales Python dasselbe im Container (siehe Schnellstart, Befehl
`python -m unittest discover -s tests -v`). Die Suite läuft auf beiden
CI-Images ohne Netzwerk grün. Arbeitsregeln für Coding-Agenten:
[`CLAUDE.md`](CLAUDE.md); Teststrategie: [`TESTSTRATEGIE.md`](TESTSTRATEGIE.md).

## Projektstruktur

```text
src/pruefstand/
  agent_cli.py, agent.py     Befehls-CLI und Dispatcher (PR-Agent-Modell)
  tools/                     ein Werkzeug je Befehl (review, describe, improve, ask, …)
  settings/                  configuration.toml und prompts.toml (Standardwerte)
  config.py                  geschichtete Konfiguration mit Schlüssel- und Typprüfung
  pr_processing.py           Diff-Parser, Zeilennummern-Format, Kompression
  git_providers.py           GitLab, Diff-Datei, lokales Git – nur lesend
  ai_handler.py              OpenAI-kompatibler Client, Record/Replay
  diff_scan.py, report.py    Secret-Heuristik, Berichtsvertrag v2
  integrations.py            GitLab-, Skill-Platform-, company-mcp-, Wiki-Adapter
sdlc-contracts/schemas/     JSON-Verträge (Bericht, Handoff, Feedback), Geschwisterrepo
eval/                        Smoke-Eval und Regressionseval-Format
examples/                    Beispielbericht, Konfiguration, Checkliste, Smoke-Diffs
security/                    Threat-Model-Vorlagen, Evidenzregister
web/                         statische Review-Oberfläche
tests/                       unittest-Suite
```

## Dokumentation

| Dokument | Inhalt |
| --- | --- |
| [`docs/USECASES.md`](docs/USECASES.md) | Anwendungsfälle mit Befehlen (Version 1.0) |
| [`docs/SPEC.md`](docs/SPEC.md) | factory-spec/v1 als Review-Maßstab |
| [`docs/AGENT.md`](docs/AGENT.md) | Referenz der Agenten-CLI |
| [`docs/INTEGRATIONEN.md`](docs/INTEGRATIONEN.md) | GitLab, Modelle, OpenRouter, Team-Kontext, Rückkanal |
| [`docs/BERICHTSVERTRAG.md`](docs/BERICHTSVERTRAG.md) | Report-Schema v2, Validierung, Migration |
| [`CHANGELOG.md`](CHANGELOG.md) | Änderungen je Version |
| [`MVP_DECISION.md`](MVP_DECISION.md) | verbindliche MVP-Grenzen, Provider-Matrix, Gates |
| [`ROADMAP.md`](ROADMAP.md) | Reifegrad, Umsetzungsplan, Release-Gates |
| [`TODO.md`](TODO.md) | offene Aufgaben |
| [`THREAT_MODEL.md`](THREAT_MODEL.md) | Bedrohungsmodell und Kontrollen |
| [`TESTSTRATEGIE.md`](TESTSTRATEGIE.md) | Teststrategie |
| `KI-Review-Pipeline für das SDLC – Projektplan.md` | Ziel, Umfang, Phasen |
| [`security/README.md`](security/README.md) | Security-/Compliance-Evidenz (keine Konformitätsaussage) |

## Grenzen

- Die Secret-Heuristik ist klein und bietet **keine Vollständigkeitsgarantie**;
  für Produktion einen dedizierten Secret-Scanner verwenden.
- Das Smoke-Eval ist um die bekannten Muster herum geschrieben; sein perfekter
  Wert ist kein Qualitätsnachweis. Unabhängig gelabelte Fälle fehlen noch.
- Modellbewertungen („erfüllt“, Konfidenz) sind Einschätzungen, keine Nachweise.
- Eingabegrenzen: 5 Mio. Zeichen, 250 000 Diff-Zeilen, 500 Befunde – darüber
  bricht die Prüfung ohne Teilbericht ab.
- Lizenz: Alle Rechte vorbehalten, keine freie Lizenz ([`LICENSE`](LICENSE)); Sicherheitsmeldungen siehe [`SECURITY.md`](SECURITY.md). Produktives VPS-Deployment der SDLC-Suite siehe [`sdlc-plattform/deploy/vps/README.md`](../sdlc-plattform/deploy/vps/README.md).

## Projektdokumente

- `CHANGELOG.md` – Änderungen je Version
- `USE-CASE.md` – Anwendungsfälle
- `WORKFLOW.md` – Ablauf, Gates und offene Punkte

## Mitwirken und Sicherheit

- **`main` ist geschützt.** Nur der Inhaber `Arnold1307` kann dort pushen oder Pull Requests mergen. Force-Push und Löschen von `main` sind für alle gesperrt.
- **Änderungen von anderen** laufen über einen eigenen Branch oder Fork und einen Pull Request. Zuständig für das Review ist laut [CODEOWNERS](.github/CODEOWNERS) der Inhaber.
- **Keine Geheimnisse ins Repo.** `.env`-Dateien und private Schlüssel sind per `.gitignore` ausgeschlossen; Secret Scanning mit Push Protection ist eingeschaltet.
- **Sicherheitslücken** bitte vertraulich melden: [SECURITY.md](SECURITY.md).

## Engineering-Leitfaden und Agenten

- [Engineering- und Spezifikationsleitfaden](docs/engineering-guide.md)
- [Agent-Anweisungen](AGENTS.md)
- [Skills](.agents/skills/) und [Agents](.agents/agents/)
