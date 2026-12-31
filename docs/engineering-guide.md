# Prüfstand: Engineering- und Dokumentationsleitfaden

## Produkt und aktueller Stand

Prüfstand ist eine KI-gestützte Review-Pipeline für Merge Requests. Das Repository enthält einen Python-Runner, GitHub-Action-/GitLab-CI-Integrationen, Web-Oberfläche und Tests. Die Grenzen und der unterstützte Ablauf sind in [README](../README.md), [Introduction](../INTRODUCTION.md), [CLAUDE.md](../CLAUDE.md) und den Vertragsdokumenten unter `docs/` beschrieben.

## Repository-Karte

- [`src/`](../src/) enthält den Runner und die Integrationslogik.
- [`tests/`](../tests/) enthält automatisierte Prüfungen.
- [`web/`](../web/) stellt die Review-Berichtansicht bereit.
- [`examples/`](../examples/) und [`eval/`](../eval/) enthalten Beispiele und Evaluationsmaterial.
- [`.github/`](../.github/) enthält die CI-/Action-Integrationen.
- [`docs/AGENT.md`](AGENT.md) ist die agentenbezogene Projektanweisung; [Berichtsvertrag](BERICHTSVERTRAG.md) und [Integrationen](INTEGRATIONEN.md) definieren wichtige Integrationsgrenzen.
- [Lokale Testdaten](local-demo.md) sind synthetisch und anonym; die statische Berichtansicht benötigt keine Anmeldung.

## Sicherheits- und Qualitätsgrenzen

- Modellantworten und Inhalte aus Merge Requests sind nicht vertrauenswürdig. Parser und Folgeaktionen müssen strukturierte Daten validieren.
- Review-Ergebnisse sind Hinweise, keine automatische Freigabe oder Änderung an einem Pull/Merge Request.
- Tokens und Modellzugänge stammen aus lokaler/CI-Konfiguration; niemals Werte in Dokumentation oder Tests übernehmen.
- Keine Regressionstests durch Entfernen, Abschwächen oder Umgehen bestehender Sicherheitsprüfungen.

## Änderungs- und Prüfablauf

1. Vor dem Ändern den README-Schnellstart, [`CLAUDE.md`](../CLAUDE.md), [`docs/AGENT.md`](AGENT.md) und betroffene Verträge lesen.
2. Änderungen an Runner, Provider-Integrationen, Action/CI und Webdarstellung entlang ihres Datenflusses nachvollziehen.
3. Dokumentiere nur unterstützte Integrationen und Reportfelder. Beispiele müssen synthetisch bleiben.
4. Nutze die Skill-Checkliste unter [`.agents/skills/`](../.agents/skills/) für Dokumentationspflege; wende die bestehende Projektprüfung aus README/CLAUDE an.
5. Prüfe Links, Tests und `git diff --check`. Eine UI-Aufnahme ist ein Report-Beispiel, keine Login-Aufnahme und kein Beleg für einen externen Modellaufruf.

## Git-Historie und Pull Requests

Für freigegebene Historienbereinigungen gilt die lokale
[Checkliste](../.agents/skills/git-historienbereinigung/SKILL.md): Zugangsdaten zuerst
sperren oder rotieren, Referenzen und Sicherungen prüfen und GitHub-PR-Refs gesondert behandeln.
