# Prüfstand: lokale, anonyme Testdaten

Architektur, Sicherheitsgrenzen und Änderungsregeln: [Engineering-Leitfaden](engineering-guide.md).

Prüfstand verarbeitet lokale Review-Eingaben und stellt Berichte ohne
Anmeldung dar. Synthetische Smoke-Eingaben liegen unter
[`examples/smoke/`](../examples/smoke/) und [`tests/`](../tests/).
Die Offline-Webansicht ist keine authentifizierte Anwendung.

![Offline-Berichtansicht mit synthetischen Testdaten](screenshots/ui.png)

Der Screenshot zeigt den erzeugten Bericht, keine Login-Seite. Tests und
Smoke-Evaluation verwenden synthetische Daten und benötigen kein Netzwerk.
Siehe [README](../README.md) und [Teststrategie](../TESTSTRATEGIE.md).
