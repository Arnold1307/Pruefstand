---
name: pruefstand-berichtsvertrag
description: "Berichtsformat von Prüfstand ändern – report.schema.json, schema_version, neues Feld, Validierung, Weboberfläche liest Bericht nicht."
---

# Berichtsvertrag

Das Schema liegt in sdlc-contracts (`schemas/report.schema.json`), die Prüfung in `src/pruefstand/report.py`, die Anzeige in `web/`.

1. Zuerst Schema und Beispiel in sdlc-contracts, dann dieses Repo.
2. Jede Änderung am Format erhöht `schema_version` und bekommt einen Migrationshinweis in `docs/BERICHTSVERTRAG.md`. Alte Versionen werden abgelehnt, nicht umgedeutet.
3. Grenzen für Text und Anzahl bleiben. Überschreitung bricht ohne Teilbericht ab.
4. `web/` bleibt ohne Netzwerkzugriff; Berichtstext wird als Text eingesetzt.
5. Beispielbericht unter `examples/` erneuern.

Fertig, wenn Berichts- und Frontend-Tests grün sind und ein alter Bericht mit klarer Meldung scheitert.
