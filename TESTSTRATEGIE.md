# Teststrategie – Prüfstand (KI-Review-Pipeline)

Stand: 5. November 2026 · Gültig für: v1.0.0

## Ziel

Die Teststrategie stellt sicher, dass der Prüfstand als deterministisches, sicheres und rückwirkungsfreies Analysewerkzeug arbeitet. Kein Befund darf ohne Nachweis erzeugt werden; keine sensiblen Daten dürfen das System unkontrolliert verlassen.

## Testpyramide

```
             /  Live-MR & CI-Pipeline  \      (Geplant: isoliertes GitLab-Projekt)
            /---------------------------\
           /   Regressionsevaluation     \     (10 synthetische Smoke-Fälle;
          /     (Precision / Recall)      \     30–50 Realdaten geplant)
         /---------------------------------\
        /      Integrations- & Adapter-     \    (GitLab-Read, MCP, Skill-Platform,
       /            Vertragstests            \    Modell-Guard, Feedback-Schema)
      /---------------------------------------\
     /          Unit- & Schematests            \  (Diff-Scanner, Report-Validator,
    /        (300 Tests, Stand 7. November 2026)     \  Frontend-Verträge, NoRedirect)
   /---------------------------------------------\
```

## Teststufen und Werkzeuge

| Stufe | Umfang | Werkzeuge | Ausführung |
| --- | --- | --- | --- |
| **Unit-Tests** | Diff-Parsing, Secret-Heuristiken, Eingabelimits, Report-Validierung v2, Transport, NoRedirect | `unittest` (Python-Stdlib) | Lokal via Docker (Python 3.12 / 3.15 Alpine gepinnt) |
| **Vertragstests** | JSON-Schemata (`report`, `review-feedback`, `agent-handoff`, `manifest`), CLI-Verhalten | `test_schema_contract.py`, `test_feedback.py`, `test_regression_eval.py` | Teil der Standard-Test-Suite |
| **Agenten-Tests** | Konfiguration (Schlüssel/Typen/Sperren), Diff-Parser und Kompression, Provider (URL-Bindung, gehärtete git-Aufrufe), alle Werkzeuge mit simuliertem Modell (Zeilenanker, Secret-Gates, Self-Reflection, Compliance), Record/Replay, OpenRouter-Anfrageform, CLI-Exit-Codes | `test_agent.py` mit `FakeHandler` statt Netzwerk | Teil der Standard-Test-Suite; Live-Modell nur über `scripts/openrouter-smoke.ps1` mit synthetischen Diffs |
| **Frontend-Verträge** | Barrierefreiheit (a11y-Attribute, Rollen, Labels), XSS-Schutz (Text-Nodes), Offline-Fähigkeit | `test_frontend.py` | Prüft statisches HTML/JS auf Sicherheits- und A11y-Vorgaben |
| **Smoke-Evaluation** | 10 synthetische Testfälle zur Verifikation von Precision und Recall | `pruefstand.eval_cli` | Schneller Heuristik-Check vor jedem Release |
| **Regressionseval** | Repositories-getrennte, unabhängig gelabelte Testfälle (Adjudikation durch 2 Reviewer) | `pruefstand.regression_eval` | Geplant für G2-Gate; Scorer und Schemata sind einsatzbereit |
| **CI-Pipeline** | Test-Matrix, SAST, Dependency-Scan, SBOM-Generierung | GitLab CI (`.gitlab-ci.yml`) | Geplant in isolierter GitLab-Instanz mit Non-Root-Runner |

## Testumgebung

- **Keine Host-Python-Abhängigkeit:** Tests laufen reproduzierbar in Docker-Containern:
  - `python:3.12.15-alpine3.24` (`sha256:b658b05ce9c4eb97ec6fc19424818a1f31993659c2b505a532f470e83807815d`)
  - `python:3.15.1-alpine3.23` (`sha256:cb295b554dbbea09b2c0e6e6d9ce55f051347c902fbb611e618c071addfb30a3`)
- **Sicherheitsisolation:** Container laufen mit `--network none`, `--read-only` und separatem TMPFS.
- **Aktueller Stand:** **111 Tests bestanden (0 Fehler, 0 Warnungen).**
