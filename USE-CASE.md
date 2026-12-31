# Anwendungsfälle – Prüfstand 1.0

Prüfstand prüft Merge Requests read-only. Die vollständigen Befehle, Konfigurationen und Ergebnisse stehen in `docs/USECASES.md`. Diese Datei gibt die Übersicht.

| # | Anwendungsfall | Befehl (Kurzform) | Modell nötig |
|---|---|---|---|
| UC-0 | Vom Kriterium zum Release-Nachweis (Haupt-Anwendungsfall) | GitHub Action mit `spec-path` und `reviews-output` | nein |
| UC-1 | Diff lokal vor dem Push prüfen | `agent_cli --local … review` | nein |
| UC-2 | MR gegen die Ticket-Spec prüfen | `spec_cli check` + `agent_cli --spec … review` | nein (Kriterien ungeprüft) |
| UC-3 | MR mit Modell prüfen (opt-in) | `agent_cli --mr_url … --spec … review` | ja, zwei Freigaben |
| UC-4 | Team-Checkliste (Compliance) | `agent_cli --checklist … compliance` | nein |
| UC-5 | Wiederkehrende Befunde als Regelvorschlag | `proposal_cli reports/*.json` | nein |
| UC-6 | Menschliches Feedback prüfen | `feedback_cli feedback.json` | nein |
| UC-7 | Ergebnis in CI als Artefakt | `agent_cli --format json --output …` | nein |

## Wer nutzt was

- **Entwickler** vor dem Merge Request: UC-1.
- **Tech Lead / QS**: UC-2 und UC-4.
- **Team-Lead**: UC-5, Regelvorschläge aus mehreren Projekten.
- **CI-Betrieb** in isolierter Umgebung: UC-7.

## Grenzen

- Keine schreibenden Aktionen: keine Kommentare, Labels, Merge-Sperren oder Autofixes. Die CI-Schranke für Sicherheitsbefunde mit Beleg (D8) ist kein Produkt-Merge-Gate.
- Keine Übergabe an ACTOR oder die Skill-Plattform; die Verträge sind nicht vereinbart.
- Befunde sind Hinweise für Menschen, keine Freigabe.
- Die Präzision ist nicht belegt; die Evaluation umfasst 10 synthetische Fälle.
- Der Live-Betrieb gegen GitLab und einen Modellanbieter ist nicht validiert.
