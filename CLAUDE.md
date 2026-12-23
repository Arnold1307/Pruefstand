# CLAUDE.md – Prüfstand (KI-Review-Pipeline)

Read-only-Version 1.0.0 einer KI-Prüfpipeline für Merge Requests nach dem Befehlsmodell von [PR-Agent](https://github.com/The-PR-Agent/pr-agent). Einstieg: `README.md`; Referenzen in `docs/` (`AGENT.md`, `INTEGRATIONEN.md`, `BERICHTSVERTRAG.md`); Änderungen in `CHANGELOG.md`. Ziel und Phasen: `KI-Review-Pipeline für das SDLC – Projektplan.md`, `ROADMAP.md`, `MVP_DECISION.md`. Offene Punkte: `TODO.md`.

## Aufbau

- `src/pruefstand/agent_cli.py`, `agent.py` – Befehle `review`, `describe`, `improve`, `ask`, `update_changelog`, `compliance`, `help`; `tools/` – ein Werkzeug je Befehl, gemeinsame Gates in `tools/base.py`
- `settings/configuration.toml`, `settings/prompts.toml` – Standardwerte und Prompts; überschreibbar über `.pruefstand.toml`/`--config` und `--abschnitt.schluessel=wert`, nur bekannte Schlüssel (`config.py`)
- `pr_processing.py` (Diff-Parser, `__new hunk__`-Format, Kompression), `git_providers.py` (nur lesend: GitLab, Diff-Datei, lokales Git mit gehärteten Aufrufen), `ai_handler.py` (OpenAI-kompatibel inkl. OpenRouter, `--record`/`--replay`), `markdown.py`
- `diff_scan.py` (Secret-Heuristiken), `report.py` (Berichtsvalidierung), `integrations.py` (GitLab-, Skill-Platform-, company-mcp-, Wiki-Adapter, v0.3-Prüfweg), weitere CLIs
- `spec.py`, `spec_cli.py` – factory-spec/v1 als Review-Maßstab (`--spec`, `pruefstand-spec check`); Vertrag in `docs/SPEC.md`
- `sdlc-contracts/schemas/report.schema.json` – Berichtsvertrag, Schema-Version 2 (`rule_id` Pflicht, `evidence` immer String)
- `eval/cases/` – 10 synthetische Smoke-Fälle; `eval/regression/` – Format, Runner (`--engine agent`) und Scorer; `examples/` – Beispielbericht, Konfiguration, Checkliste, Smoke-Diffs
- `security/` – Security-/Compliance-Evidenzprozess; `sdlc-contracts/schemas/agent-handoff.schema.json` – vorbereiteter Agenten-Rückkanal
- `web/` – statische Review-Oberfläche ohne Netzwerkzugriff; `scripts/` – Hilfsskripte (OpenRouter-Smoke-Test)
- `tests/` – unittest, inkl. statischer Frontend-Verträge; Modellpfad mit `FakeHandler`, nie mit Netzwerk

## Harte Regeln

- **Nur Standardbibliothek**, Python ≥ 3.12. Keine Abhängigkeiten hinzufügen, solange der Produktions-Stack nicht entschieden ist. **Ausnahme:** das Vertragspaket `sdlc-contracts` (`>=2.0,<3`, CI-Pin 2.2.0) für Format-Parser und Schemas (factory-spec/v1, Berichts- und Übergabe-Schemas). Nur für Tests: `jsonschema` (Extra `test`) für den Schematest der Ereignis-Sender. Keine weiteren Ausnahmen ohne Eintrag hier.
- **Read-only:** GitLab- und Kontextzugriff nur lesend. Modellverarbeitung bleibt aus, bis Source-Verarbeitung und Provider ausdrücklich konfiguriert sind. Keine MR-Kommentare, Labels, Commits, Skill-Veröffentlichung oder Codeausführung; `config.publish_output` bleibt gesperrt.
- **Keine Secrets im Bericht:** Fundstellen werden beschrieben, der Secret-Text selbst nie ausgegeben oder geloggt.
- Eingabegrenzen (5 Mio. Zeichen, 250 000 Diff-Zeilen, 500 Funde) nicht aufweichen; Überschreitung bricht ohne Teilbericht ab.
- Schema-Änderungen nur mit neuer `schema_version` und Migrationshinweis in `docs/BERICHTSVERTRAG.md`; alte Versionen ablehnen statt umdeuten.
- Eval-Fälle nur mit synthetischen Strings, nie mit echten Tokens.
- Stil- und Formatbefunde sind standardmäßig aus; Befunde brauchen Belege, eine Modell-Erklärung allein ist kein Beleg. Modellbefunde müssen auf eine hinzugefügte Zeile zeigen.
- Externe Integrationen bleiben standardmäßig deaktiviert. Secret-Funde blockieren Modellübertragung; die lokale Heuristik bietet keine Vollständigkeitsgarantie.
- Modellfreigabe, Endpunkte und Schlüssel nur über geschützte Umgebungsvariablen, nie über TOML, CLI-Argumente oder Repository-Dateien.
- Agentenübergabe und Skill-Regelvorschläge werden nur als Artefakte vorbereitet, bis Empfänger und Schreibvertrag vorhanden und separat geprüft sind.
- Compliance-Register und Scanner sind Evidenzquellen, keine Aussage über CRA-, ISO-27001- oder DORA-Konformität.

- **Nie grün ohne Prüfung:** Fehlt der Diff oder scheitert eine angeforderte Prüfung, ist das Gate nicht bestanden und der Grund steht im Bericht. Kein Ausweichen auf einen anderen Diff-Bereich.
- Im Pull Request kommen Spec und Architekturregeln aus dem Ziel-Branch, nie still aus dem Pull Request. Bei `push` zählt der ganze Push.
- Als Testbeleg zählen nur Testdateien; für den Release-Nachweis nur volle Verweise wie `SPEC-21#AK-1`.

## Verifizieren

```bash
PYTHONPATH=src python -m unittest discover -s tests -v   # 408 Tests (Stand 23. Dezember 2026, lokal Python 3.15)
PYTHONPATH=src python -m pruefstand.eval_cli             # Smoke-Eval, Precision/Recall
```

Unter PowerShell `$env:PYTHONPATH = "src"` setzen; ohne lokales Python im gepinnten Container (Befehl in `README.md`). `python3` ist auf dem Windows-Host nur der Store-Platzhalter und blockiert – nicht aufrufen. Änderungen an `web/` brauchen grüne Frontend-Vertragstests. Neue Funktionen in `CHANGELOG.md` und der passenden Datei unter `docs/` nachtragen.

## Agenten und Skills für diesen Code

Vor dem Start die passende Datei lesen; Claude Code lädt sie selbst.

| Datei | Wofür |
|---|---|
| [`pruefstand-befehl`](.claude/skills/pruefstand-befehl/SKILL.md) | Skill: Befehl oder Werkzeug von Prüfstand ergänzen oder ändern |
| [`pruefstand-eval-fall`](.claude/skills/pruefstand-eval-fall/SKILL.md) | Skill: Eval- oder Replay-Fall für Prüfstand anlegen |
| [`pruefstand-berichtsvertrag`](.claude/skills/pruefstand-berichtsvertrag/SKILL.md) | Skill: Berichtsformat von Prüfstand ändern |
| [`pruefstand-sperren-reviewer`](.claude/agents/pruefstand-sperren-reviewer.md) | Agent: Prüft Prüfstand-Änderungen gegen die harten Regeln |

## Bezug zu anderen Projekten

Prüfstand ist der einzige Review-Weg im SDLC-Portfolio (Pontix wurde am 12.12.2026 entfernt). Prüfstand soll Befunde künftig an ACTOR zurückmelden und Team-Regeln aus company-mcp und Wissen aus company-brain als Prüfkontext nutzen (siehe `TODO.md` und `MVP_DECISION.md`).
