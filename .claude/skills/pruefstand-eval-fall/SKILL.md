---
name: pruefstand-eval-fall
description: "Eval- oder Replay-Fall für Prüfstand anlegen – übersehener Befund, Fehlalarm, neue Regel, Precision und Recall, Modellvergleich."
---

# Eval-Fall

1. Jeder gemeldete Fehlalarm und jeder übersehene Fund wird zuerst ein Fall, dann ein Fix.
2. Kleiner synthetischer Diff unter `eval/cases/`, Eintrag in `eval/manifest.json`. Token-Formen künstlich und erkennbar falsch.
3. Zu jedem Treffer-Fall ein ähnlicher harmloser Fall, sonst steigt nur der Recall.
4. Fälle mit aufgezeichneter Modellantwort liegen unter `eval/replay/<fall>/` mit `expected.toml`.
5. Ausführen: `python -m pruefstand.eval_cli` und `python -m pruefstand.replay --dir eval/replay --engine local`.

Fertig, wenn die Werte vor und nach der Änderung im PR stehen. Zehn Smoke-Fälle belegen keine allgemeine Güte; das gehört in den Satz dazu.
