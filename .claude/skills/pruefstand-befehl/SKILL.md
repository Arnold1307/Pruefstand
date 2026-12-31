---
name: pruefstand-befehl
description: "Befehl oder Werkzeug von Prüfstand ergänzen oder ändern – review, describe, improve, ask, compliance, Prompt, Einstellung, Modell-Gate."
---

# Befehl und Werkzeug

1. Test zuerst, mit `FakeHandler` und ohne Netzwerk.
2. Werkzeug als Unterklasse von `BaseTool` unter `src/pruefstand/tools/`. Vor jedem Modellaufruf entscheidet `model_ready()`; diese Sperren stehen an einer Stelle und werden nicht nachgebaut.
3. Modelltext nur über `safe_text` übernehmen, IDs über `stable_id`. Ein Befund zeigt auf eine hinzugefügte Zeile im Diff.
4. Registrieren in `src/pruefstand/tools/__init__.py` und `src/pruefstand/agent.py` (Befehl, Zweck, Aliasse).
5. Standardwerte in `src/pruefstand/settings/configuration.toml`, Prompt in `src/pruefstand/settings/prompts.toml`. Zugänge und Freigaben kommen nur aus Umgebungsvariablen.
6. `docs/AGENT.md` und `CHANGELOG.md` nachziehen.

Fertig, wenn auch der Fall „Modell gesperrt“ und „ungültige Modellantwort“ getestet sind und beide nicht grün enden.
