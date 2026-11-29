# data-init (Pruefstand)

Eigenstaendiges Spring-Boot-Programm nur fuer die lokale Entwicklung. Ein Start legt deterministische lokale Daten an: mehrere Benutzer und mehrere unterschiedliche Szenarien, plus die lokalen Saetze, die diese Szenarien brauchen.

Lokale Pruef-Fixtures fuer Diff-Review, Secret-Stopp und Regelentwurf. Keine Datenbank.

## Start

```text
mvn -f data-init/pom.xml spring-boot:run
```

Standard ist ../../data-init/Pipeline: eigener Ordner je Projekt unter data-init neben den Projekten, ohne fuehrenden Punkt.

Anderes Zielverzeichnis:

```text
mvn -f data-init/pom.xml spring-boot:run -Dspring-boot.run.arguments=--data-init.dir=../../data-init/Pipeline
```

Ein zweiter Start auf dasselbe Verzeichnis schreibt dieselben Benutzer- und Szenario-Identitaeten neu. Die Profile `prod`, `production` und `kubernetes` werden abgelehnt.

Dieses Modul hat keine Pipeline. Es gibt keinen GitHub-Actions-Job, keinen Deploy und keinen Golden-Path-Dienst dafuer.
