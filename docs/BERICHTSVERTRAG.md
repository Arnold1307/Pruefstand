# Berichtsvertrag (Report-Schema v2)

Alle Prüfwege – `scan_cli`, `integrated_cli`, `agent_cli review`/`compliance`
und die Regressionsläufe – erzeugen denselben Bericht nach
[`schema/report.schema.json`](../schema/report.schema.json).

```json
{
  "schema_version": 2,
  "project": "gruppe/projekt",
  "commit_sha": "abcdef012345",
  "rule_version": "prototype-1",
  "findings": [
    {
      "id": "PS-AI-1a2b3c4d5e6f",
      "rule_id": "negative-amount",
      "file": "src/pay.py",
      "line": 11,
      "category": "bug",
      "severity": "medium",
      "confidence": 0.6,
      "title": "Null wird nicht abgelehnt",
      "explanation": "…",
      "evidence": "…",
      "status": "open"
    }
  ]
}
```

| Feld | Regel |
| --- | --- |
| `category` | `functional`, `bug`, `security`, `tests`, `architecture`, `other` |
| `severity` | `critical`, `high`, `medium`, `low`, `info` |
| `status` | `open`, `accepted`, `dismissed`, `resolved` |
| `line` | positive Ganzzahl oder `null` (kein Zeilenanker) |
| `confidence` | 0–1, nicht kalibriert |
| `evidence` | immer String (`""` wenn kein Beleg); eine Modell-Erklärung allein ist kein Beleg |
| Texte | höchstens 8 000 Zeichen |
| `findings` | höchstens 500 |

ID-Präfixe: `PS-SECRET-` (Secret-Heuristik), `PS-AI-` (Modellbefund aus
`review`), `PS-CMP-` (Compliance-Regel). IDs sind deterministisch aus Datei,
Zeile und Regel abgeleitet.

Der Validator (`python -m pruefstand.cli bericht.json`) lehnt unbekannte
Felder, doppelte IDs, unbekannte Werte, ungültige Zeilen/Konfidenzen, zu große
Berichte und ungültige Commit-SHAs ab. Exit-Code 0 = gültig (normalisierter
Bericht auf stdout), 2 = ungültig.

Secret-Funde beschreiben nur Regel und Fundstelle; der Secret-Wert selbst wird
nie gespeichert oder ausgegeben.

## Migration von Schema v1

Seit v0.2.0 gilt Schema v2: `rule_id` ist Pflicht, `evidence` muss ein String
sein. v1-Berichte werden bewusst abgelehnt statt umgedeutet. Migration:
`schema_version` auf `2` setzen, jedem Befund eine sinnvolle `rule_id` geben
(unbekannt: `legacy-unclassified`) und `evidence` als String führen (`""`, wenn
kein Beleg vorliegt).

Schema-Änderungen erfolgen nur mit neuer `schema_version` und Migrationshinweis.
