# Prüfstand 1.0 – Anwendungsfälle

Jeder Anwendungsfall nennt den Befehl, die nötige Konfiguration und das Ergebnis.
Alle Befehle sind read-only. Ein Modell läuft nur, wenn du es ausdrücklich
freigibst (siehe unten). Die Befehle sind mit den im Repo enthaltenen Tests
abgedeckt; der Live-Betrieb gegen GitLab und einen Modellanbieter ist noch
nicht validiert.

Setup (Windows PowerShell, aus dem Repo-Verzeichnis). Die Befehle laufen ohne
Installation über `python -m`; es gibt keine Abhängigkeiten:

```powershell
$env:PYTHONPATH = "src"
```

Zuordnung der Befehlsnamen: `pruefstand-agent` = `python -m pruefstand.agent_cli`,
`pruefstand-spec` = `python -m pruefstand.spec_cli`, `pruefstand-rule-proposals` =
`python -m pruefstand.proposal_cli`, `pruefstand-feedback` = `python -m pruefstand.feedback_cli`.

---

## UC-0: Lückenlos vom Kriterium zum Release (Haupt-Anwendungsfall)

> Als Release-Verantwortliche möchte ich für jeden Merge sehen, welche Kriterien ein Test nennt und was nicht
> geprüft wurde, damit ich eine Auditfrage aus dem Bericht beantworte statt aus dem Gedächtnis.

**Wer:** Tech Lead oder QS in einem Team, das KI-generierten Code einsetzt und Freigaben belegen will.

1. SpecLab exportiert die freigegebene Spec `SPEC-21` als `factory-spec.md`.
2. Ein Test nennt `SPEC-21#AK-1`.
3. Die Action prüft den Pull Request und zeigt Kriterien ohne Test sowie nicht gelaufene Prüfungen.
4. Nach dem Merge schreibt sie den Eintrag in `reviews.json`.
5. ReleaseProof baut daraus den Nachweis für das Release.

**Abnahme:** Ein Checkout ohne Historie meldet Exit 2 statt grün. Eine Spec im Pull Request belegt sich nicht
selbst. Eine ausgefallene Prüfung erzeugt keinen Eintrag. Tests: `tests/test_action_trust.py`,
`tests/test_release_evidence.py`.

## UC-1: Diff lokal vor dem Push prüfen (ohne Modell)

**Wer:** Entwickler vor dem Merge Request.
**Ziel:** Hartcodierte Secrets und grobe Hinweise (Aufwand, Testdateien) vor dem Push sehen.

```powershell
git diff main...HEAD > change.diff
python -m pruefstand.agent_cli --diff change.diff --project core/pay --commit (git rev-parse HEAD) review
```

Oder direkt aus dem Checkout, ohne Diffdatei:

```powershell
python -m pruefstand.agent_cli --local --repo . --base main --project core/pay review
```

**Ergebnis:** Markdown-Bericht mit Aufwand, Testhinweis, Secret-Funden und dem
Hinweis „Modellverarbeitung ist deaktiviert“. Exit-Code 0; mit `--fail-on-findings`
Exit-Code 1, wenn Befunde existieren.

---

## UC-2: Merge Request gegen die Ticket-Spec prüfen

**Wer:** Tech Lead oder QS, der prüft, ob der Code die Akzeptanzkriterien umsetzt.
**Voraussetzung:** Ein Markdown-Export `factory-spec/v1` aus SpecLab (Format: [`SPEC.md`](SPEC.md)).

```powershell
python -m pruefstand.spec_cli check spec.md
python -m pruefstand.agent_cli --diff change.diff --project core/pay --commit abc1234 --spec spec.md review
```

**Ergebnis:** Der Bericht nennt die Spec und die Anzahl der Kriterien. Ohne
aktives Modell steht dort „vorhanden, aber nicht geprüft“. Mit Modell (UC-3)
gehen die Kriterien in den Prüfkontext. Fehlt die Spec, steht im Bericht
„Spec-Kontext fehlt: Akzeptanzkriterien nicht geprüft“.

---

## UC-3: Merge Request mit Modell prüfen (opt-in)

**Wer:** Team mit freigegebenem Modellanbieter (siehe `MVP_DECISION.md`, Abschnitt 5).
**Voraussetzung:** Diese Variablen müssen gesetzt sein; Endpunkte und Schlüssel
kommen nur aus der Umgebung, nie aus einer Datei im Repo:

```powershell
$env:PRUEFSTAND_LLM_ENABLED = "true"
$env:PRUEFSTAND_LLM_ALLOW_SOURCE = "true"     # explizite Freigabe für Quellcode
$env:PRUEFSTAND_LLM_BASE_URL = "https://<freigegebener-endpunkt>/v1"
$env:PRUEFSTAND_LLM_MODEL = "<modell-id>"
$env:PRUEFSTAND_LLM_API_KEY = "<schluessel>"
```

```powershell
python -m pruefstand.agent_cli --mr_url https://gitlab.example/group/pay/-/merge_requests/42 --spec spec.md review
```

**Gates, die vor jeder Modellanfrage greifen:**
- Secret-Indikatoren in Diff, Titel, Beschreibung oder Team-Kontext blockieren die Anfrage.
- Befunde ohne Beleg auf einer **hinzugefügten** Zeile werden verworfen und gezählt.
- Ein MR-URL-Host, der nicht zu `PRUEFSTAND_GITLAB_URL` passt, wird abgelehnt; das Token geht nie an fremde Hosts.

**Ergebnis:** Bericht mit geprüften und ungeprüften Bereichen. Modellbefunde
sind Hinweise für den Menschen, keine Freigabe.

---

## UC-4: Team-Checkliste (Compliance) ausführen

**Wer:** QS oder Security, die Team-Regeln als Checkliste pflegen.

```powershell
python -m pruefstand.agent_cli --diff change.diff --project core/pay --commit abc1234 --checklist examples/compliance-checklist.toml compliance
```

**Ergebnis:** Tabelle je Regel mit Status „nicht prüfbar“ (kein Muster-Treffer,
menschlich prüfen) oder einem Treffer. „erfüllt“ vom Modell ist eine Einschätzung,
kein Nachweis.

---

## UC-5: Wiederkehrende Befunde als Regelvorschlag entwerfen

**Wer:** Team-Lead, der aus mehreren Projekten lernen will, welche Fehler sich wiederholen.
**Voraussetzung:** Mehrere Prüfberichte im JSON-Format (`--format json`).

```powershell
python -m pruefstand.agent_cli --diff a.diff --project core/a --commit 1110aaa --format json --output reports/a.json review
python -m pruefstand.agent_cli --diff b.diff --project core/b --commit 2220bbb --format json --output reports/b.json review
python -m pruefstand.agent_cli --diff c.diff --project core/c --commit 3330ccc --format json --output reports/c.json review
python -m pruefstand.proposal_cli reports/a.json reports/b.json reports/c.json --minimum-projects 3 --output proposals.json
```

**Ergebnis:** `proposals.json` mit Status `draft` und `requires_human_approval: true`.
Die Datei bleibt lokal. Eine Übergabe an die Skill-Plattform ist nicht enthalten,
weil der Empfänger und sein Schreibvertrag noch nicht vereinbart sind.

---

## UC-6: Menschliches Feedback zur Review-Oberfläche prüfen

**Wer:** Reviewer, der Befunde im Browser bewertet und den Export archiviert.

```powershell
python -m pruefstand.feedback_cli feedback.json
```

**Ergebnis:** Der Export wird gegen `sdlc-contracts/schemas/review-feedback.schema.json` geprüft; auf stdout
steht das normalisierte JSON. Es gibt keine Übertragung.

---

## UC-7: Ergebnis in CI als Artefakt ablegen

**Wer:** CI-Betrieb in einer isolierten Runner-Umgebung ohne Netzwerkzugriff auf Modelle.

```powershell
python -m pruefstand.agent_cli --diff change.diff --project $env:CI_PROJECT_PATH --commit $env:CI_COMMIT_SHA --format json --output pruefstand-review.json review
```

**Ergebnis:** JSON-Artefakt, das die Review-Oberfläche lädt. Exit-Code 0 bei
Erfolg, 2 bei ungültiger Eingabe oder Konfiguration.

---

## Nicht im Umfang von 1.0

- Schreibende Aktionen (Kommentare, Labels, Autofix). Die CI-Schranke für Sicherheitsbefunde (D8) ist kein Produkt-Merge-Gate.
- Diff-Ansicht mit Sprung zu einem Befund in der Review-Oberfläche (P1 im `ROADMAP.md`).
- Übergabe an ACTOR oder die Skill-Plattform (Verträge fehlen).
- Belegte Präzision und Recall; die Evaluation umfasst derzeit 10 synthetische Fälle.
