# factory-spec/v1 – Vertrag für Prüfstand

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

## Prüfen vor dem Review

```powershell
pruefstand-spec check spec.json     # Ausgabe: Zusammenfassung oder Fehler, Exit 2 bei Fehler
pruefstand-agent --diff change.diff --project core/pay --commit abc1234 --spec spec.json review
```

Das Schema ist bewusst klein. Ein eigener Schemavertrag für die Übergabe von
SpecLab nach Prüfstand ist noch nicht vereinbart (siehe `ROADMAP.md`, P1).
