# Workflow – Prüfstand 1.0

Der Ablauf einer Prüfung vom Merge Request bis zur menschlichen Freigabe. Der Prüfstand schreibt nie zurück: Er erzeugt Berichte, und ein Mensch entscheidet.

## Prüfablauf

```
Merge Request (GitLab, Diffdatei oder lokaler Checkout)
      │
      ▼
[1] Eingabe lesen          Diff, Titel, Beschreibung, optional Spec und Checkliste
      │
      ▼
[2] Deterministische Prüfung  Secret-Muster, Aufwand, Test-Hinweis (immer, ohne Modell)
      │
      ▼
[3] Gate vor dem Modell    Secret-Indikator in Diff/Titel/Beschreibung/Team-Kontext? → kein Modellaufruf
      │                    Modell nicht freigegeben (zwei Schalter)? → kein Modellaufruf
      ▼
[4] Modell (optional)      Befunde nur mit Beleg auf einer hinzugefügten Zeile; sonst verworfen und gezählt
      │
      ▼
[5] Bericht               Markdown oder JSON (Schema v2); Exit 0, bei --fail-on-findings Exit 1, bei Eingabefehler Exit 2
      │
      ▼
[6] Mensch                 prüft Befunde, entscheidet über Freigabe und Merge
```

## Regelkreis über mehrere Projekte (Regelvorschläge)

```
Berichte aus mehreren Projekten (--format json)
      │
      ▼
proposal_cli  --minimum-projects N   (nur Muster, die in N Projekten auftreten)
      │
      ▼
proposals.json   Status: draft, requires_human_approval: true
      │
      ▼
Mensch prüft Vorschläge
      │
      ▼
Übergabe an Skill-Plattform: nicht aktiv (Verträge fehlen)
```

## Rollen

| Schritt | Wer | Aktion |
|---|---|---|
| Lokale Prüfung | Entwickler | `agent_cli --local … review` vor dem Push |
| Spec-Abgleich | Tech Lead / QS | `spec_cli check`, dann `review --spec` |
| Modellfreigabe | Team mit freigegebenem Anbieter | Setzt die zwei Schalter und Endpunkt aus der Umgebung |
| Freigabe | Mensch | Liest Bericht, entscheidet |

## Abweichungen

- **Spec ungültig**: `spec_cli` meldet Exit 2; der Bericht nennt die Akzeptanzkriterien als nicht geprüft.
- **Secret-Fund**: Der Modellaufruf entfällt; der Secret-Text erscheint nie im Bericht.
- **Fremder Host in der MR-URL**: Abbruch; das Token geht nie an fremde Hosts.

## Offen

- Live-Lauf gegen einen echten MR in isolierter GitLab-CI.
- Unabhängig gelabelter Eval-Datensatz.
- Receiver-Verträge zu ACTOR und Skill-Plattform.
