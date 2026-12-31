# Prüfstand — Einstieg für neue Mitwirkende

Prüfstand ist eine read-only Python-Review-Pipeline für Diffs und Merge
Requests. Der Runner führt zuerst deterministische Prüfungen aus (unter anderem
eine Secret-Heuristik), kann nach ausdrücklicher Konfiguration ein OpenAI-
kompatibles Modell hinzunehmen und erzeugt strukturierte Berichte. Er schreibt
nicht in GitLab und wendet keine Vorschläge an.

## Status und Grenzen

Der Stand ist ein Technikprototyp, Version 1.0.0. Provider und Integrationen
sind implementiert und getestet, aber nicht allgemein gegen Live-Dienste
validiert. Die Prüfung ist kein Produktiv-Merge-Gate; der GitLab-CI-Job kann
bei belegten Sicherheitsbefunden fehlschlagen. Der Secret-Scan ist eine
Heuristik ohne Vollständigkeitsgarantie. Siehe [Roadmap](ROADMAP.md) und
[MVP-Entscheidungen](MVP_DECISION.md).

## Runner und Web-Oberfläche

CLI, GitHub Action und GitLab CI führen den Prüf-Runner aus. Er liest einen
Diff (Datei, lokales Git oder konfigurierter Provider), prüft und validiert
Berichte und legt Artefakte wie Markdown, JSON und SARIF ab. `web/` ist eine
statische, lokale Oberfläche, die einen bereits erzeugten Bericht lädt; sie
ist kein Server und stellt selbst keine Netzwerkverbindung her.

![Lokale Web-Ansicht für einen geladenen Bericht; der Runner produziert die Prüf-Artefakte separat.](docs/screenshots/ui.png)

[Architekturdiagramm](docs/overview.svg) ·
[Berichts- und Web-Referenz](docs/AGENT.md) ·
[Integrationen](docs/INTEGRATIONEN.md).

## Lokal prüfen

Benötigt Python 3.12 oder neuer. Im PowerShell-Terminal aus dem Repository:

```powershell
$env:PYTHONPATH = "src"
python -m pruefstand.agent_cli help
python -m unittest discover -s tests -v
python -m pruefstand.eval_cli
```

Tests und Smoke-Eval nutzen synthetische Daten und benötigen kein Netzwerk.
Modellverarbeitung bleibt standardmäßig deaktiviert. Einrichtung und
Schutzvorkehrungen zum Aktivieren stehen in der [README](README.md#modell-anbinden)
und [Integrationsreferenz](docs/INTEGRATIONEN.md); niemals Geheimnisse in
TOML- oder Berichtsdateien ablegen.

## Dokumentation

Beginne mit [README.md](README.md) für Schnellstart, Befehle und Action-Nutzung.
Die [CLI-Referenz](docs/AGENT.md), [Berichtsvertrag](docs/BERICHTSVERTRAG.md),
[Spezifikationsformat](docs/SPEC.md) und [Teststrategie](TESTSTRATEGIE.md)
führen in die jeweiligen Bereiche.

## Lokale Testdaten

Der Offline-Runner verarbeitet synthetische Eingaben unter `examples/smoke/`
und `tests/`; die Berichtansicht hat keine Anmeldung.
[Screenshot und Testhinweise](docs/local-demo.md).

## Engineering-Leitfaden und Agenten

- [Engineering- und Spezifikationsleitfaden](docs/engineering-guide.md)
- [Agent-Anweisungen](AGENTS.md)
- [Skills](.agents/skills/) und [Agents](.agents/agents/)
