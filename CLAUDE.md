# CLAUDE.md – Prüfstand (KI-Review-Pipeline)

Read-only-Prototyp v0.3.0 einer KI-Prüfpipeline für Merge Requests. Überblick und Befehle: `README.md`. Ziel und Phasen: `KI-Review-Pipeline für das SDLC – Projektplan.md`, `ROADMAP.md`, `MVP_DECISION.md`. Offene Punkte: `TODO.md`.

## Aufbau

- `src/pruefstand/` – `diff_scan.py` (Secret-Heuristiken), `report.py` (Berichtsvalidierung), `integrations.py` (opt-in GitLab-, Skill-Platform-, company-mcp-, OpenWiki- und Modelladapter), CLIs
- `schema/report.schema.json` – Berichtsvertrag, Schema-Version 2 (`rule_id` Pflicht, `evidence` immer String)
- `eval/cases/` – 10 synthetische Smoke-Fälle; `eval/regression/` – Format, Runner und Scorer für gelabelte Regressionsevals; `examples/` – Beispielbericht
- `security/` – Security-/Compliance-Evidenzprozess; `schema/agent-handoff.schema.json` – vorbereiteter Agenten-Rückkanal
- `web/` – statische Review-Oberfläche ohne Netzwerkzugriff
- `tests/` – unittest, inkl. statischer Frontend-Verträge (Sprache, Bedienbarkeit, sichere Textausgabe)

## Harte Regeln

- **Nur Standardbibliothek**, Python ≥ 3.12. Keine Abhängigkeiten hinzufügen, solange der Produktions-Stack nicht entschieden ist.
- **Read-only:** GitLab- und Kontextzugriff nur lesend. Modellverarbeitung bleibt aus, bis Source-Verarbeitung und Provider ausdrücklich konfiguriert sind. Keine MR-Kommentare, Skill-Veröffentlichung oder Codeausführung.
- **Keine Secrets im Bericht:** Fundstellen werden beschrieben, der Secret-Text selbst nie ausgegeben oder geloggt.
- Eingabegrenzen (5 Mio. Zeichen, 250 000 Diff-Zeilen, 500 Funde) nicht aufweichen; Überschreitung bricht ohne Teilbericht ab.
- Schema-Änderungen nur mit neuer `schema_version` und Migrationshinweis im README; alte Versionen ablehnen statt umdeuten.
- Eval-Fälle nur mit synthetischen Strings, nie mit echten Tokens.
- Stil- und Formatbefunde sind standardmäßig aus; Befunde brauchen Belege, eine Modell-Erklärung allein ist kein Beleg.
- Externe Integrationen bleiben standardmäßig deaktiviert. Secret-Funde blockieren Modellübertragung; die lokale Heuristik bietet keine Vollständigkeitsgarantie.
- Agentenübergabe und Skill-Regelvorschläge werden nur als Artefakte vorbereitet, bis Empfänger und Schreibvertrag vorhanden und separat geprüft sind.
- Compliance-Register und Scanner sind Evidenzquellen, keine Aussage über CRA-, ISO-27001- oder DORA-Konformität.

## Verifizieren

```bash
PYTHONPATH=src python -m unittest discover -s tests -v   # 73 Tests; beide gepinnten CI-Python-Images lokal grün
PYTHONPATH=src python -m pruefstand.eval_cli             # Smoke-Eval, Precision/Recall
```

Unter PowerShell `$env:PYTHONPATH = "src"` setzen. Änderungen an `web/` brauchen grüne Frontend-Vertragstests.

## Bezug zu anderen Projekten

Pontix hat mit dem Label `ai-review` bereits ein KI-Review für GitLab-MRs. Prüfstand soll Befunde künftig an Flightdeck/ACTOR zurückmelden und Team-Regeln aus der Skill-Plattform und OpenWiki als Prüfkontext nutzen (siehe `TODO.md` und `MVP_DECISION.md`).
