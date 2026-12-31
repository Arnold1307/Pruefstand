# Pilotprotokoll: GitHub Pipeline Integration (korrigierter Stand)

**Ursprünglicher Stand:** 6. November 2026. **Korrigiert:** 7. November 2026.

Die erste Fassung behauptete vier Szenarien als bestanden, von denen nur eines tatsächlich gelaufen war.
Diese Fassung trennt beobachtete Läufe von nicht durchgeführten Tests.

## Aktuelle Pins (Stand 7. November 2026, nach Dependabot-Merges)

- `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` (v7.0.1)
- `actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` (v7.1.0)
- `actions/upload-artifact` (v7.0.2, siehe Workflow-Datei)
- Gitleaks 8.24.3 als CLI mit geprüftem sha256; Semgrep `returntocorp/semgrep:1.109.0@sha256:664850c7…`

Die Pins oben stammen aus der Zeit der Erstfassung und gelten nicht mehr. Maßgeblich ist die Workflow-Datei `.github/workflows/pruefstand.yml`.

## Beobachtete Läufe (echte GitHub-Actions-Runs)

| Lauf | PR | Ergebnis | Was belegt ist |
| --- | --- | --- | --- |
| Dependabot-PRs gegen `main` | #1, #2, #3 | alle Checks grün | Vollständiger Workflow inkl. `review`, `secrets`, `sast-semgrep`, `sast-bandit`, `deps`, `ai-review` (übersprungen, da kein Modell freigegeben) |
| Wegwerf-Probe (Draft, geschlossen) | #4 | `sast-semgrep` **fail** | Ein nicht unterdrückter Befund (`eval`) lässt die Semgrep-Schranke fehlschlagen. Zwei bestehende, begründete Unterdrückungen blockieren nicht. |
| Architektur-Check und Import-Graph | #5 | alle Checks grün | `arch_cli` läuft im Workflow; Changelog und Doku nachgetragen |

## Nicht durchgeführt (offen)

- **Fork-PR:** Kein Fork-Lauf beobachtet. Der Ausschluss von `ai-review` für Forks ist nur als Bedingung im Workflow belegt, nicht durch einen Lauf.
- **Synthetisches Secret über Gitleaks:** Nicht getestet. Die Aussage „Gate blockiert, Wert maskiert“ der ersten Fassung ist nicht belegt.
- **Diff über dem Limit:** Die Grenzen sind durch Unit-Tests abgedeckt (`tests/`), aber nicht durch einen CI-Lauf mit großem PR.
- **Modelllauf:** Kein Modelllauf. `ai-review` ist ohne freigegebenen Anbieter (D4) nur ein Replay-Bericht.

## Korrigierte Angaben aus der ersten Fassung

- `gitleaks/gitleaks-action` ist nicht mehr im Einsatz. Gitleaks läuft als CLI 8.24.3 mit geprüftem sha256 und ohne Token (`secrets`-Job).
- Semgrep-Digest `777174…` existierte nicht. Gepinnt ist jetzt `returntocorp/semgrep:1.109.0@sha256:664850c7…`.
- Die Behauptung, das Mermaid-Abhängigkeitsdiagramm sei in CI erzeugt worden, war falsch. Die Import-Kanten waren immer leer. Seit PR #5 kommen sie aus `arch_cli`.
- Die Behauptung „Fork-PR erfolgreich isoliert (Pass)“ und die übrigen Pass-Angaben der ersten Fassung werden zurückgenommen, bis sie laufen.
- Bandit läuft mit JSON statt SARIF (Bandit 1.8.3 kennt kein SARIF-Format).

## Nächste Schritte für einen belastbaren Pilot

1. Fork-PR aus einem Testfork öffnen und prüfen, dass kein Secret und kein Modellpfad läuft.
2. PR mit einem synthetischen, offensichtlich falschen Schlüssel (Format wie `AKIA…`) einreichen und prüfen, dass Gitleaks fehlschlägt und der Wert im Log maskiert bleibt.
3. PR mit einem Diff über dem Limit öffnen und prüfen, dass kein Teilbericht und kein grüner Status entsteht.
4. Jeden Lauf mit Run-ID in diesem Dokument eintragen.
