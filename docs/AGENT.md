# Agenten-CLI (`pruefstand-agent`)

Für den Einstieg siehe [README](../README.md) und
[INTRODUCTION](../INTRODUCTION.md); [Architekturdiagramm](overview.svg)
ordnet die CLI und die lokale Berichtsanzeige ein. Die UI-Aufnahme zeigt
die separate Browseransicht ([Screenshot](screenshots/ui.png)).
Bei SARIF-Importen zeigt der Viewer eine fehlende Einschätzung als „nicht
angegeben“; schema-v2-Berichte müssen weiterhin eine Konfidenz enthalten.
Ein leerer Filter kann direkt zurückgesetzt werden; Berichte ohne offene
Befunde werden davon unterschieden.

Die Agenten-CLI übernimmt das Befehlsmodell von
[PR-Agent](https://github.com/The-PR-Agent/pr-agent): ein Werkzeug pro Befehl,
ein Modellaufruf pro Werkzeug (bei `improve` zwei), Konfiguration und Prompts
in TOML, Diff-Kompression und austauschbare Quellen. Anders als PR-Agent
veröffentlicht sie nichts.

```text
pruefstand-agent [Quelle] [Optionen] [--abschnitt.schluessel=wert ...] <befehl> [argumente]
```

## Quellen

| Option | Quelle | Hinweise |
| --- | --- | --- |
| `--diff DATEI --project P --commit SHA` | lokaler Unified Diff | optional `--title`, `--description-file` |
| `--local [--repo PFAD] [--base REF]` | eigener Git-Checkout, `git diff <base>...HEAD` | Standard `--base main`; Projektname = Verzeichnisname |
| `--mr_url URL` | GitLab-MR | URL muss mit `PRUEFSTAND_GITLAB_URL` beginnen |
| (keine) | GitLab-MR aus `PRUEFSTAND_GITLAB_PROJECT` / `PRUEFSTAND_GITLAB_MR_IID` | read-only Token, siehe [`INTEGRATIONEN.md`](INTEGRATIONEN.md) |

`--local` ruft nur `git rev-parse`, `git diff` und `git log` auf. Externe
Diff-Treiber, Textconv-Filter, fsmonitor und Pager sind pro Aufruf
abgeschaltet, damit eine Repository-Konfiguration keine Programme starten kann.
`--base` muss eine einfache Ref sein (kein `..`, keine Option).

## Befehle im Detail

### `review`

Erzeugt immer einen schema-v2-Bericht (`--format json` → Feld `report`) und
eine Einschätzung (`review`): Aufwand 1–5, relevante Tests, Sicherheitsbedenken,
Zusammenfassung.

- Ohne Modell: lokale Secret-Funde; Aufwand nach Diffgröße; Test-Hinweis nach
  Dateipfaden.
- Mit Modell: zusätzlich bis zu `pr_reviewer.num_max_findings` Befunde. Jeder
  Befund muss Datei und Zeilennummer einer **hinzugefügten** Zeile nennen,
  gültige Kategorie/Schwere/Konfidenz haben und darf keine Secret-Indikatoren
  enthalten – sonst wird er verworfen und in den Hinweisen gezählt. Wiederholt
  das Modell einen Befund, bleibt er einmal erhalten. Lokale Secret-Funde
  bleiben maßgeblich für „Sicherheitsbedenken“.
- Stilbefunde sind aus (`pr_reviewer.include_style_findings=false`).
- Mit `--spec <datei>` (factory-spec/v1, siehe [`SPEC.md`](SPEC.md)) werden die
  Akzeptanzkriterien als Daten in den Modellkontext übergeben. Der Bericht nennt
  immer, ob sie übergeben, nicht geprüft oder gar nicht vorhanden waren. Eine
  Spec ist kein Beleg: „Kriterium erfüllt“ ist eine Modelleinschätzung.

### `describe`

Titelvorschlag, Typ/Label-Vorschläge (nur aus `pr_description.custom_labels`),
Zusammenfassung, Walkthrough je Datei mit +/- Zeilen. Der MR selbst wird nicht
verändert; Labels werden nur angezeigt.

### `improve`

Code-Vorschläge, die auf einer hinzugefügten Zeile beginnen (Spanne höchstens
200 Zeilen). Wie bei PR-Agent bewertet ein zweiter Modellaufruf jeden Vorschlag
mit 0–10 (**Self-Reflection**); Vorschläge unter
`pr_code_suggestions.suggestions_score_threshold` (Standard 1) entfallen, der
Rest wird nach Bewertung sortiert. Abschalten:
`--pr_code_suggestions.self_reflection=false`. Vorschläge werden nie angewendet.

### `ask "<Frage>"`

Beantwortet eine Frage nur aus Diff und Kontext. Die Frage gilt als
nicht vertrauenswürdige Eingabe, ist auf 2 000 Zeichen begrenzt und wird vor
der Übertragung auf Secrets geprüft.

### `update_changelog`

Keep-a-Changelog-Entwurf (Abschnitt + Stichpunkte). Ohne Modell wird der
MR-Titel übernommen. `CHANGELOG.md` wird nie verändert.

### `compliance`

Prüft gegen eine Team-Checkliste in TOML
([Beispiel](../examples/compliance-checklist.toml)), angegeben über
`--checklist` oder `PRUEFSTAND_COMPLIANCE_FILE` – **nie** über die
Repository-Konfiguration, weil der Inhalt an das Modell geht.

```toml
[[rules]]
id = "no-payment-logging"            # kebab-case, eindeutig
title = "Zahlungsdaten nie loggen"
description = "IBAN, Kartennummern und CVC nicht loggen."
category = "security"                # functional|bug|security|tests|architecture|other
severity = "high"                    # critical|high|medium|low|info
pattern = '(?i)\blog.*\bcard_?number\b'  # optional, deterministisch
```

Regeln mit `pattern` (Python-Regex, ≤ 200 Zeichen, auf die ersten 2 000
Zeichen jeder hinzugefügten Zeile) laufen auch ohne Modell; Treffer werden
Befunde ohne Zeileninhalt. Das Modell setzt den Status der übrigen Regeln, kann
einen Muster-Treffer aber nicht aufheben; ein Modell-Verstoß ohne gültigen
Zeilenanker zählt als „nicht prüfbar“. Checklisten sind vertrauenswürdige
Betreiber-Eingaben – ein pathologischer Regex kann langsam sein.

### `help`

Befehlsübersicht; braucht keine Quelle.

## Konfiguration

Drei Ebenen, jede spätere überschreibt die frühere:

1. Standardwerte: `src/pruefstand/settings/configuration.toml`
2. `.pruefstand.toml` im Arbeitsverzeichnis oder `--config DATEI`
   ([Beispiel](../examples/pruefstand.toml))
3. CLI: `--abschnitt.schluessel=wert`, z. B. `--pr_reviewer.num_max_findings=3`

Nur vorhandene Schlüssel sind erlaubt; Werte werden in den Typ des
Standardwerts umgewandelt, sonst bricht die CLI mit Exit-Code 2 ab. Gesperrt
bzw. begrenzt:

| Schlüssel | Regel |
| --- | --- |
| `config.publish_output` | nur `false` – Prüfstand veröffentlicht nie |
| `config.max_model_chars` | 1 000 – 200 000 |
| `config.output_format` | `markdown` oder `json` |
| `pr_reviewer.num_max_findings` | 0 – 50 |
| `pr_code_suggestions.num_code_suggestions` | 0 – 20 |
| `pr_code_suggestions.suggestions_score_threshold` | 0 – 10 |
| `pr_description.custom_labels` | 1 – 20 einzeilige Labels à ≤ 40 Zeichen |

Modellfreigabe, Endpunkte und Schlüssel stehen **nie** in TOML, sondern nur in
geschützten Umgebungsvariablen. In CI wird ein leeres `--config` übergeben,
damit ein MR seine eigene Prüfkonfiguration nicht ändern kann. Außerhalb von CI
gilt eine Repository-`.pruefstand.toml` als nicht vertrauenswürdig:
`extra_instructions` und `ignore_globs` beeinflussen, was das Modell sieht.

### Prompts

`src/pruefstand/settings/prompts.toml` enthält je Werkzeug die Anweisungen
(`string.Template`-Platzhalter wie `$diff`). Diff, MR-Titel/-Beschreibung,
Fragen, Team-Regeln und Checklisten stehen nur im User-Teil und sind im
System-Prompt als nicht vertrauenswürdige Daten markiert. Das Modell antwortet
in JSON (statt PR-Agents YAML), damit die Standardbibliothek genügt.

## Diff-Kompression

Der Diff wird je Datei geparst und im PR-Agent-Format mit Zeilennummern der
neuen Datei dargestellt:

```text
## Datei: 'src/pay.py'

@@ def pay(amount):
__new hunk__
10      total = amount
11 +    if amount < 0:
__old hunk__
     total = amount
-    log(total)
```

Dateien mit den meisten hinzugefügten Zeilen kommen zuerst, bis
`config.max_model_chars` erreicht ist. Binärdateien, reine Löschungen und
`pr_compression.ignore_globs` werden übersprungen. Nicht mehr passende Dateien
stehen in den Hinweisen des Ergebnisses – Reviewer sehen also, was das Modell
nicht geprüft hat.

## Gates vor jeder Modellanfrage

1. Kein Handler konfiguriert → nur deterministische Prüfungen.
2. Secret-Indikator in Diff (hinzugefügt, entfernt, Kontext), MR-Titel oder
   -Beschreibung → keine Übertragung.
3. Kein prüfbarer Diff im Budget → keine Anfrage.
4. Team-Kontext laden; Secret-Indikator darin → keine Anfrage.
5. Antwort validieren: Schema, Zeilenanker, erlaubte Werte, keine Secrets;
   Markdown-Ausgabe maskiert HTML aus Modelltexten.

Die Heuristik kann nicht beweisen, dass ein Diff secret-frei ist.

## Ausgabe

- Markdown (Standard), angelehnt an PR-Agent-Kommentare, mit Hinweisen und Fußzeile.
- `--format json`: `{"tool", "model_used", "notes", ...}`; bei `review` und
  `compliance` enthält `report` einen schema-v2-Bericht. Die Review-Oberfläche
  (`web/index.html`) lädt `review`-JSON direkt.

## Record & Replay

```powershell
pruefstand-agent ... --record lauf.jsonl review   # live, hängt Antworten an
pruefstand-agent ... --replay lauf.jsonl review   # offline, kostenlos, deterministisch
```

`--record` speichert je Anfrage einen SHA-256-Fingerabdruck (Modell, System-
und User-Prompt) und die Modellantwort – keine Prompts, keine Diffs. `--replay`
beantwortet nur exakt gleiche Anfragen; jede Änderung an Prompt, Einstellung,
Diff oder Kontext bricht mit einer klaren Meldung ab. Replay braucht keine
Modellfreigabe, die Gates laufen trotzdem. Für Prompt-Vergleiche über das
Regressionseval siehe [`eval/regression/README.md`](../eval/regression/README.md).

## Bewusst nicht übernommen

Veröffentlichen als MR-Kommentar, Webhook-Betrieb, Labels setzen,
Changelog committen, übernehmbare Vorschläge, LiteLLM (Abhängigkeit) und
YAML-Antworten. Schreibende Funktionen brauchen zuerst einen geprüften
Empfänger- bzw. Schreibvertrag (siehe [`MVP_DECISION.md`](../MVP_DECISION.md)).
