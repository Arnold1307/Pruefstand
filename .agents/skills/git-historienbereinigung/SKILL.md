---
name: git-historienbereinigung
description: Use when planning or performing Git history cleanup, removing sensitive data or identities, or checking GitHub pull-request refs.
---

# Git-Historienbereinigung

1. Umfang und gewünschte Wirkung klären: Identitäten oder Daten ersetzen ist nicht dasselbe
   wie Commits löschen. Repositories, Branches, Tags, Ersatzwerte und Auswirkungen erfassen.
   Force-Push, mögliche Änderungen von Schutzregeln und Archivstatus ausdrücklich freigeben
   lassen; PR- oder Repository-Löschung benötigt eine gesonderte Entscheidung.
2. Geheimnisse zuerst beim Anbieter sperren oder rotieren. Keine Werte in Logs, Berichte oder
   Support-Anfragen schreiben. Beteiligte koordinieren, Remote-Refs und Regeln erfassen und
   lokale Änderungen sowie eine überprüfte, zugriffsbeschränkte Sicherung bewahren.
3. In einem getrennten Klon mit einem geeigneten Werkzeug wie `git-filter-repo` arbeiten.
   Autor, Committer, Co-Author-Trailer, Nachrichten, Tags und gegebenenfalls Dateiinhalte
   getrennt prüfen. Binärdateien und LFS bei Bedarf gesondert untersuchen.
4. Alle vorgesehenen Branches und Tags sowie die erreichbare Historie prüfen. Bei reinen
   Metadatenänderungen Dateibäume, Commit-Anzahl und Elternbeziehungen mit der Sicherung
   vergleichen. Geänderte Signaturen, Scanner-Grenzen und offene Prüflücken benennen.
5. Vor dem Push Remote-Refs erneut abgleichen; nur freigegebene Refs mit explizitem Lease
   und, falls unterstützt, atomar aktualisieren. Bei Abweichung stoppen. Schutzregeln und
   Archivstatus nach genehmigter temporärer Änderung auch im Fehlerfall wiederherstellen und
   prüfen. Andere Klone und Forks abstimmen, damit alte Historie nicht zurückkehrt.
6. GitHub-PR-Refs sind per Push nicht überschreibbar. Alte Commits, PR-Texte und Kommentare
   können weiterhin erreichbar sein; die Contributor-Anzeige kann zwischengespeichert sein.
   Bei nicht anderweitig entschärfbaren sensiblen Daten kann GitHub Support nach Prüfung
   interne PR-Refs entfernen; betroffene alte Diffs wären dann nicht mehr sichtbar.
   Kein Erfolg ohne Prüfung behaupten und keine Bereinigung durch Repo-Löschung voraussetzen.
7. Vor Veröffentlichung Sperrung von Zugangsdaten und verfügbare Branches, Tags, PR-Inhalte,
   Forks und weitere Kopien prüfen; nicht überprüfbare Bereiche und offene Risiken nennen.

Maßgeblich für GitHub-Grenzen und Angaben an den Support ist die
[GitHub-Anleitung](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).
