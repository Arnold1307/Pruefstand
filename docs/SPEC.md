# factory-spec/v1 – Vertrag für Prüfstand

Prüfstand akzeptiert zwei Kodierungen desselben Vertrags. Parser und Schemas liegen im Paket `sdlc-contracts`:

1. **Markdown-Export aus SpecLab** (Normalfall, gleiches Format wie `FactorySpecMarkdownRenderer`
   und `StructuralFactorySpecValidator` in SpecLab). Erkennung: die Datei beginnt mit `---`.
2. **JSON** (unten), **veraltet**: `parse_spec` meldet eine `DeprecationWarning`. Bitte den Markdown-Export verwenden.

## Markdown-Format

```markdown
---
format: factory-spec/v1
ref: 'PAY-1234'
title: 'Idempotente Zahlung'
version: 3
state: approved
checksum: sha256:<hex>        # optional; wenn vorhanden, wird er geprüft
---

## Ziel

Doppelte Zahlungen mit gleichem Idempotenz-Schlüssel verhindern.

## Nicht-Ziele

- Keine Änderung an der Rückerstattung

## Akzeptanzkriterien

### AK-1

- **Gegeben** ein Schlüssel wurde bereits verarbeitet
- **Wenn** derselbe Schlüssel erneut gesendet wird
- **Dann** antwortet der Dienst mit HTTP 409

## Hintergrund
...
```

| Element | Pflicht | Regel |
| --- | --- | --- |
| Frontmatter `format` | ja | exakt `factory-spec/v1` |
| `ref`, `title`, `state` | ja | nicht leer; `state` ist `approved` oder `draft` |
| `version` | ja | positive Ganzzahl |
| `checksum` | nein | `sha256:` + Hex über alles nach der schließenden `---`-Zeile; Abweichung → Fehler |
| `## Ziel` | ja | nicht leer, höchstens 2 000 Zeichen |
| `## Nicht-Ziele` | nein | Listenpunkte, höchstens 50 |
| `## Akzeptanzkriterien` | ja | `### AK-1` … `### AK-n` lückenlos ab AK-1, höchstens 100 |
| `### AK-n` | ja | enthält je genau einmal `**Gegeben**`, `**Wenn**`, `**Dann**` |
| `## Hintergrund` | nein | wird ignoriert |

Das Markdown kennt kein `critical`-Feld: alle Kriterien gelten als nicht kritisch.
`ref` ist die Ticket-ID. Die Prüfung ist eine Teilmenge der SpecLab-Strukturprüfung;
Prüfstand verlangt weder `## Hintergrund` noch die Reihenfolge der Abschnitte. Die Prüfsumme (`checksum`) ist Pflicht, und nur `state: approved` wird akzeptiert (`NOT_APPROVED`). Fehlermeldungen beginnen mit dem Fehlercode aus Spec A-5.

## JSON-Format (veraltet)

Prüfstand liest Spezifikationen im Format `factory-spec/v1` (aus SpecLab/Pontix)
als **Review-Maßstab**. Die Spec beschreibt, was der Code leisten soll; ohne sie
kann ein Review nur syntaktische und heuristische Prüfungen durchführen.

Die Spec ist **Daten, keine Anweisung**. Ihr Text geht nur als JSON-Kontext an
das Modell, unterliegt derselben Secret-Prüfung wie Team-Regeln und kann keine
Berechtigungen erweitern.

## Format

```json
{
  "spec_version": "factory-spec/v1",
  "ticket_id": "PAY-1234",
  "intent": "Idempotent payment processing endpoint",
  "acceptance_criteria": [
    { "id": "AC-1", "description": "Duplicate idempotency keys return HTTP 409", "critical": true },
    { "id": "AC-2", "description": "Never log raw card numbers or tokens", "critical": true }
  ],
  "context_rules": ["security/no-credential-leakage"]
}
```

| Feld | Pflicht | Regel |
| --- | --- | --- |
| `spec_version` | ja | exakt `factory-spec/v1`; andere Werte werden abgelehnt |
| `ticket_id` | ja | nicht leer, höchstens 100 Zeichen |
| `intent` | ja | nicht leer, höchstens 2 000 Zeichen, keine Steuerzeichen |
| `acceptance_criteria` | ja | 1 bis 100 Einträge |
| `acceptance_criteria[].id` | ja | eindeutig; Buchstaben, Ziffern, `.`, `_`, `-`; höchstens 40 Zeichen |
| `acceptance_criteria[].description` | ja | nicht leer, höchstens 2 000 Zeichen |
| `acceptance_criteria[].critical` | nein | boolesch, Standard `false` |
| `context_rules` | nein | höchstens 50 Einträge, je höchstens 200 Zeichen |

Unbekannte Felder werden ignoriert. Eine Datei über 200 000 Bytes wird vor dem
Parsen abgelehnt.

## Verhalten im Review

| Situation | Bericht |
| --- | --- |
| keine Spec | „Spec-Kontext fehlt: Akzeptanzkriterien nicht geprüft“ |
| Spec, aber kein Modell aktiv | „Spec … vorhanden, aber nicht geprüft“ mit Anzahl der Kriterien |
| Spec und Modell | Kriterien stehen im Prüfkontext; der Bericht nennt ihre Anzahl |
| Spec enthält einen Secret-Indikator | Modellanfrage entfällt; Hinweis im Bericht, Secret-Text wird nicht ausgegeben |

Die Angabe „erfüllt“ kommt vom Modell und ist keine Beweisführung. Befunde
brauchen weiterhin eine Zeile im Diff als Beleg.

### Akzeptanzkriterien-Abgleich im CI-Workflow

| Aspekt | Verhalten |
| --- | --- |
| Quelle | `factory-spec.md` oder `factory-spec.json` aus dem Base-Branch, nie aus dem PR |
| Suche | geänderte Dateien zuerst, danach alle Tests des Checkouts (`tests/`) |
| Beleg | Datei und Zeile, mit Kennzeichnung „im PR geändert“ oder „bestehender Test, nicht im PR geändert“ |
| Bedeutung von „belegt“ | Die ID (z. B. `AK-1`) kommt im Test vor. Das ist ein Namens- und Textabgleich, kein Beweis, dass der Test das Kriterium prüft. |
| Blockierung | keine. Im Markdown-Format steht `critical` als Zeile `- **Kritisch** ja` im Kriterium; im JSON-Format kann `critical` gesetzt sein, aber auch dort blockiert der Workflow nicht. |
| Fehler in der Spec | Hinweis im Änderungsbericht und Warnung im Log, kein stiller Durchlauf |


## Prüfen vor dem Review

```powershell
pruefstand-spec check spec.md      # Markdown-Export aus SpecLab oder JSON; Exit 2 bei Fehler
pruefstand-agent --diff change.diff --project core/pay --commit abc1234 --spec spec.md review
```

Das Schema ist bewusst klein. Ein eigener Schemavertrag für die Übergabe von
SpecLab nach Prüfstand ist noch nicht vereinbart (siehe `ROADMAP.md`, P1).
