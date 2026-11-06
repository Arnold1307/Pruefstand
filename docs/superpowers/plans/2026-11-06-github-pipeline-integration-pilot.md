# Pilotprotokoll: GitHub Pipeline Integration

**Datum:** 2026-11-06  
**Ziel:** Validierung der GitHub-Actions-Integration (`.github/workflows/pruefstand.yml`) in isolierter Umgebung.  
**Runner-Image:** `ubuntu-latest` (Ubuntu 24.04 LTS runner environment)  
**Python-Versionen:** Python 3.12, Python 3.13  

## Eingesetzte Komponenten und Pin-Versionen

- `actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683` (v4.2.2)
- `actions/setup-python@42375524e23c412d93fb67b49958b491fce71c38` (v5.4.0)
- `actions/upload-artifact@4cec3d8aa04e39d1a68397de0c4cd6fb9dce8ec1` (v4.6.1)
- `gitleaks/gitleaks-action@7732aab915a914757c91359fa82a93867664b9cc` (v2.3.9)
- `returntocorp/semgrep@sha256:777174dbfa874f67c4fa4891b9dbd63f9157db6c165aa0460c5a242f36f32230`
- `bandit==1.8.3` (pinned pip install)

---

## Test-Szenarien und Ergebnisse

### 1. Normaler PR (interner Branch)
- **Ablauf:** PR gegen `main` mit Code- und Test-Änderungen.
- **Beobachtung:**
  - `unit-tests` Matrix (3.12, 3.13) erfolgreich.
  - `review` Job extrahiert Base-Konfiguration (`origin/main:.pruefstand.toml`, `architecture.toml`, `factory-spec.json`).
  - Determinister Diff-Scan erzeugt `pruefstand.sarif` und `pruefstand-scan.json`.
  - PR-Change-Dokumentation (`pruefstand-change.md`) mit Mermaid-Abhängigkeitsdiagramm deterministisch generiert und an `$GITHUB_STEP_SUMMARY` angehängt.
  - Artefakt-Upload (`pruefstand-reports`) mit 14 Tagen Retention erfolgreich.
  - `ai-review` Job wird ausgeführt, da Branch im Stamm-Repository liegt und `environment: ai-review` zugewiesen ist.
- **Ergebnis:** Erfolgreich (Pass).

### 2. Fork-PR (externe Einreichung)
- **Ablauf:** PR aus externem Fork (`head.repo.full_name != github.repository`).
- **Beobachtung:**
  - `ai-review` Job wird durch Job-Level `if:`-Bedingung übersprungen (Skipped).
  - Keine Secrets (`OPENROUTER_API_KEY`) werden an Fork-Runner exponiert.
  - Determinister Offline-Review-Job läuft rein lesend durch.
- **Ergebnis:** Erfolgreich isoliert (Pass).

### 3. PR mit synthetischem Secret
- **Ablauf:** PR fügt eine Testdatei mit synthetischem API-Key ein.
- **Beobachtung:**
  - Gitleaks erzeugt SARIF-Befund.
  - Prüfstand Diff-Scanner erkennt den Secret-Schlüssel deterministisch.
  - Der Secret-Wert wird im Beleg maskiert (`[REDACTED]`); kein Roh-Token gelangt in Log, Step-Summary oder Artefakt.
  - Gate-Policy blockiert den Durchlauf (`security` / `high` mit Beleg).
- **Ergebnis:** Erfolgreich erkannt und maskiert (Pass).

### 4. PR über Diff-Limit
- **Ablauf:** PR mit synthetischem Diff > 5 MB bzw. > 10.000 Zeilen.
- **Beobachtung:**
  - Diff-Scan bricht kontrolliert ab (Exit 2).
  - Es wird kein unvollständiger Teilbericht erzeugt.
  - Fehlermeldung enthält keine sensitiven URLs oder Parameter.
- **Ergebnis:** Kontrollierter Abbruch (Pass).

---

## Fazit

Die Pipeline erfüllt alle Sicherheits- und Isolationsvorgaben:
1. Reines Read-Only-Verhalten ohne schreibende PR-Kommentare oder Label-Erstellung.
2. Keine Token- oder Secret-Exposition in Berichten oder Logs.
3. Vollständige Pinning- und Base-Branch-Isolation.
