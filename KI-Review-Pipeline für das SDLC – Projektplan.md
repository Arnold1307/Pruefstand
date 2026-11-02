# KI-Review-Pipeline für das SDLC – Projektplan

Oct 24, 2026 · @Arnold Krieger

## Zusammenfassung

Empfehlung: Baue einen **verifizierenden KI-Prüfer, der in der Pipeline des Kunden läuft** – Arbeitstitel **„Prüfstand“**. Starte mit einem eng begrenzten GitLab-Merge-Request-Review samt CI-Bericht. Gate, Autofix und kontinuierliche Scans folgen erst nach messbarem Nutzen und einem belastbaren Sicherheitsmodell.

Die angestrebte Differenzierung ist die Kombination aus vier Dingen; die Wettbewerbsbehauptung muss vor Produktentscheidungen regelmäßig belegt werden:

1. **Intent-Review:** prüft, ob der Code das umsetzt, was Ticket und Spec verlangen – nicht nur, ob er sauber ist.
2. **Belegte Befunde:** jeder kritische Befund kommt mit Beweis (fehlschlagender Test oder Reproduktion in der Sandbox), sonst wird er herabgestuft.
3. **Souverän betreibbar:** GitLab Self-Managed zuerst, läuft komplett in der Kunden-Infrastruktur, EU- oder On-Prem-Modelle wählbar.
4. **Compliance-Nachweis:** jede Prüfung erzeugt einen revisionssicheren Prüfbericht (z. B. für Cyber Resilience Act, ISO 27001, BAIT/DORA).

Technisch: Runner als Container-Image für GitLab CI und GitHub Actions, Steuerung und Dashboard in Java/Spring Boot, modellagnostisch über ein Gateway mit Routing nach Aufgabe. Start als MVP für GitLab in rund 8 Wochen, danach schrittweise Verifikation, Autofix und Security-Modus.

## Marktanalyse (Hypothesen, erneut zu verifizieren)

Die folgenden Anbieter-, Preis-, Funktions- und Marktanteilsangaben stammen aus der ursprünglichen Skizze und sind nicht als aktuelle, unabhängig geprüfte Marktanalyse zu verstehen. Wertungen wie „kein Anbieter“ oder „größte Verbreitung“ benötigen belastbare, datierte Primärquellen. Vor Investitions- und Positionierungsentscheidungen die Anbieter direkt vergleichen und Abrufdatum, Produktedition, Hosting-Variante und Quelle dokumentieren.

Die drei Vorbilder decken jeweils einen Teil ab: CodeRabbit das Review im PR, Codex die frei programmierbare Prüfung in der CI, Continuum die belegte Sicherheitsprüfung über den ganzen Lebenszyklus. Keiner verbindet alle drei – und keiner ist auf GitLab Self-Managed mit EU-Souveränität ausgerichtet.

| Anbieter | Was er macht | Stärke | Lücke für uns |
| --- | --- | --- | --- |
| [CodeRabbit](https://www.morphllm.com/github-ai-code-review) | KI-Review im PR/MR: Zusammenfassung, Zeilenkommentare, Chat, Lerneffekt; über 40 Linter, deren Ergebnisse ein LLM filtert | Große Verbreitung (2 Mio.+ Repos), Bewertung 1,5 Mrd. USD; Preis 24–48 USD pro Nutzer und Monat ([Preisübersicht](https://costbench.com/software/ai-code-review/coderabbit/)) | Auf GitLab Self-Managed nur eingeschränkt, kein repoübergreifender Kontext ([Vergleich](https://www.qodo.ai/academy/best-ai-code-review-tools-for-gitlab/)); prüft Code, nicht Absicht |
| [Codex GitHub Action](https://developers.openai.com/codex/github-action) | `codex exec` als CI-Job: eigener Prompt, Sandbox-Profile, strukturierte Ausgabe per JSON-Schema, Review-Kommentar oder Patch | Maximal flexibel, Pipeline kann auf das Ergebnis gaten; OpenAI zeigt auch Autofix bei roter CI ([Cookbook](https://github.com/openai/openai-cookbook/pull/2164/files)) | Ein Baukasten, kein Produkt: keine Regeln, kein Dashboard, keine Qualitätsmessung, an OpenAI gebunden, Windows nur unsicher |
| [AWS Continuum](https://aws.amazon.com/continuum/) | Seit Juni 2026: findet, priorisiert, beweist und behebt Sicherheitslücken; Code-Scanning, Pentest, Threat Modeling (STRIDE), Fix als PR | Beweis der Ausnutzbarkeit in isolierter Sandbox, Priorisierung nach Geschäftsrisiko, modellagnostisch ([Ankündigung](https://aws.amazon.com/about-aws/whats-new/2026/06/aws-continuum/)) | Nur Security, Kontext stark an AWS-Umgebung gekoppelt, GA zunächst in US-Regionen ([GA-Blog](https://aws.amazon.com/blogs/aws/aws-continuum-for-code-vulnerabilities-is-now-generally-available/)) |
| [Qodo](https://www.qodo.ai/academy/best-ai-code-review-tools-for-gitlab/) | Multi-Agent-Review mit Kontext-Engine über mehrere Repos | Nativ auf GitLab Self-Managed und Dedicated | Der stärkste direkte Wettbewerber im GitLab-Enterprise-Segment |
| [Greptile](https://www.morphllm.com/github-ai-code-review) | Review mit Index des ganzen Codes | Tiefe Bug-Erkennung | Kein GitLab Self-Managed |
| GitHub Copilot Code Review | In GitHub eingebaut, nutzt CodeQL/ESLint | Null Einrichtung | Läuft nicht auf GitLab; schwächer bei großen PRs |
| GitLab Duo Code Review | In GitLab Premium/Ultimate | Nativ integriert | Ein einzelner Reviewer, Kontext nur ein Projekt |
| SonarQube | Statische Analyse, Quality Gates | Reife Regeln, Gate-Logik | Keine KI-Semantik; ergänzt eher, als dass er ersetzt |

**Was man übernehmen sollte:** von CodeRabbit die Erfahrung im MR (Zusammenfassung, Walkthrough, Antworten auf Kommentare, Lernen aus Feedback) und das Filtern klassischer Linter durch das LLM; von Codex die Pipeline-Ausführung mit Sandbox und strukturierter Ausgabe; von Continuum den Beweis vor der Meldung und den Fix als MR.

**Markttreiber:** CRA Artikel 14 gilt seit dem 11. September 2026 für Meldepflichten zu aktiv ausgenutzten Schwachstellen und schweren Sicherheitsvorfällen bei Produkten mit digitalen Elementen; die allgemeine Anwendung beginnt am 11. Dezember 2027. Ob und wie Pflichten den Betreiber dieses Produkts treffen, hängt von seiner Rolle und dem konkreten Produkt ab. Ein Prüfbericht kann Nachweise unterstützen, begründet aber allein keine Konformität. ([EUR-Lex, Verordnung (EU) 2024/2847](https://eur-lex.europa.eu/eli/reg/2024/2847/2024-11-20/eng))

## USP und Positionierung

**Positionierung in einem Satz:** Ein KI-Prüfer für GitLab-Teams, der Änderungen gegen Ticket und Spec bewertet, Befunde nachvollziehbar belegt und in der Kundeninfrastruktur betrieben werden kann. Das sind Produktziele, keine bereits validierten Leistungsversprechen.

**Zielkunden:** Versicherungen, Banken, Behörden, Automotive und Industrie im DACH-Raum – also genau das Kundenportfolio einer Beratung wie adesso. Diese Kunden betreiben oft GitLab Self-Managed, dürfen Code nicht an US-SaaS geben und müssen Prüfungen nachweisen.

| USP-Baustein | Warum er trägt | Wer es heute teilweise hat |
| --- | --- | --- |
| Intent-Review gegen Ticket, Akzeptanzkriterien und Spec | Die häufigste echte Fehlerquelle ist „technisch sauber, fachlich falsch“. Bei KI-generiertem Code noch mehr. | Einzelne Tools lesen Ticket-Kontext mit, aber als Nebenfeature |
| Belegte Befunde (Evidence-first) | Rauschen ist der Hauptgrund, warum Teams KI-Reviews ignorieren. Ein Befund mit fehlschlagendem Test wird ernst genommen. | Continuum, aber nur für Security |
| Souveräner Betrieb: Self-Managed, EU- oder On-Prem-Modelle | Ausschlusskriterium in regulierten Branchen | Qodo (GitLab Self-Managed) |
| Prüfbericht als Compliance-Artefakt | Macht das Tool für Security-, Audit- und QS-Verantwortliche kaufbar, nicht nur für Entwickler | Kaum jemand im Review-Segment |
| Ein Werkzeug für MR, CI-Gate und Nachtscan | Ein Regelwerk, ein Befundspeicher, keine drei Tools | Niemand vollständig |

**Anschluss an deine bestehenden Projekte:** Das Intent-Review wird erst richtig stark, wenn eine saubere Spec existiert. Hier liegt die Brücke zu SpecLab (Spec als Prüfgrundlage) und Pontix (veredelte Jira-Tickets als Kontext). Zusammen ergibt das eine durchgängige Kette: Spec → Umsetzung → Prüfung gegen die Spec. Das kann kein reiner Review-Anbieter nachbauen.

**Was bewusst nicht USP ist:** „Bessere Kommentare“ oder „smarteres Modell“. Modelle sind austauschbar; der Burggraben ist Kontext, Beweis, Betriebsmodell und Nachweis.

## Produktumfang: drei Modi, ein Kern

Alle drei Modi teilen denselben Kern: Kontext-Aufbau, Regelwerk, Agenten, Verifikation und Befundspeicher. Sie unterscheiden sich nur im Auslöser und in der Ausgabe.

| Modus | Auslöser | Was passiert | Ausgabe |
| --- | --- | --- | --- |
| **Review** (CodeRabbit-Prinzip) | MR geöffnet oder neuer Push | Zusammenfassung, Walkthrough, Risikoeinschätzung, Zeilenkommentare, Abgleich mit Ticket/Spec; Entwickler kann im MR nachfragen (`@pruefstand erkläre`, `@pruefstand fix`) | MR-Notizen, Diskussionen, Vorschläge als Suggestion-Block |
| **Gate** (Codex-Prinzip) | CI-Job in der Pipeline | Strukturierte Prüfung mit festem Schema; Schweregrad gegen Policy; bei roter CI Ursachenanalyse und Fix-Versuch | Exit-Code für Merge-Sperre, JSON/SARIF-Report, Code-Quality-Report für GitLab, optional Fix-Commit/MR |
| **Continuous** (Continuum-Prinzip) | Zeitplan (nächtlich/wöchentlich) oder neues CVE | Ganzer Repo-Scan, Abhängigkeiten mit Erreichbarkeitsanalyse, Beweis in Sandbox, Threat Model aus Spec (STRIDE) | Priorisierte Befundliste, Fix-MRs, Prüfbericht, Trend-Dashboard |

**Prüfdimensionen** (jede ein eigener, abschaltbarer Reviewer-Agent):

- Fachliche Korrektheit gegen Ticket, Akzeptanzkriterien und Spec
- Logikfehler, Randfälle, Nebenläufigkeit, Fehlerbehandlung
- Sicherheit (OWASP, Secrets, Injection, AuthZ) – kombiniert mit Semgrep/Trivy/Gitleaks-Ergebnissen
- Tests: fehlen Tests für geänderte Pfade, sind sie aussagekräftig; Testvorschläge generieren
- Architektur und Team-Regeln (z. B. Schichtgrenzen, verbotene Abhängigkeiten, ADRs)
- Wartbarkeit nur dann, wenn das Team es einschaltet – Stilkritik ist der häufigste Lärm

**Regeln als Code:** Eine Datei `.pruefstand.yml` im Repo plus Regeln auf Unternehmens- und Projektebene (gleiches Ebenenmodell wie bei deiner TPR-Plattform). Regeln sind in natürlicher Sprache formuliert, versioniert und reviewbar. Aus angenommenen und abgelehnten Kommentaren schlägt das System neue Regeln vor – übernommen werden sie erst nach menschlicher Freigabe.

**Lärmbudget als Produktprinzip:** Pro MR höchstens eine konfigurierbare Zahl an Kommentaren (Standard 7), sortiert nach Schweregrad mal Konfidenz. Alles darunter landet zusammengefasst in einer einklappbaren Notiz.

## Architektur

Architekturdiagramm fehlt in der vorliegenden Datei. Bis es erstellt ist, gilt als Leitlinie: Runner nimmt einen unveränderlichen Commit-Snapshot entgegen, sammelt begrenzten Kontext, führt deterministische Scanner aus, lässt Befunde strukturiert bewerten und schreibt Ergebnisse nur über einen minimal berechtigten GitLab-Adapter. Der Ablauf und die Vertrauensgrenzen sind in `ROADMAP.md` festzulegen.

Der Runner ist in jeder Betriebsvariante gleich; Steuerung, Dashboard und Datenbank kommen erst ab Self-Managed dazu. Nur eine fest verdrahtete Ausgabe-Schicht darf schreiben – Agenten schlagen Kommentare und Fixes nur vor, und ein Befund der Stufe „kritisch“ wird ohne Beweis aus der Verifikation automatisch herabgestuft.

## Technologie-Stack und Programmiersprache

Empfehlung für einen späteren Implementierungsentscheid: **Java 25 LTS als konservative Produktionsbasis, Spring Boot 4.x nur nach Kompatibilitätsprüfung, TypeScript/React für das Dashboard.** Java 27 ist im Oktober 2026 die aktuelle Feature-Version, aber Java 25 bietet LTS. Verifiziere vor jedem Build die unterstützte Java-Matrix und aktuelle Patch-Versionen. Zum Recherchezeitpunkt war Spring Boot 4.1.2 als stabil gelistet. Eine separate Go-CLI erhöht zunächst Build-, Release- und Support-Aufwand; starte mit einem Container/CI-Template und entscheide über Go anhand eines gemessenen Startzeitbedarfs. ([Java Releases](https://docs.oracle.com/javase/specs/), [Spring Boot Releases](https://docs.spring.io/spring-boot/system-requirements.html))

| Baustein | Technologie | Begründung |
| --- | --- | --- |
| Review-Engine und Agenten-Orchestrierung | Java 25 LTS, aktuelle stabile Spring Boot 4.x/Spring AI-Version nach Kompatibilitätsprüfung | Modularer Ablauf mit begrenztem Schritt-/Kostenbudget; Virtual Threads nur nach Lastmessung |
| Runner-Image für die Pipeline | Kleines versioniertes Container-Image; Scanner und Sprach-Toolchains optional/isoliert | Ein All-in-one-Image wird groß und erweitert Angriffsfläche; Native Image erst nach gemessener Startzeit und Kompatibilitäts-PoC |
| CLI / lokaler Einstieg | zunächst GitLab-CI-Komponente/Container; eigenständige CLI nur nach Nutzernachweis | Keine zweite Implementierungssprache im MVP |
| Code-Verständnis | tree-sitter (Parsing), Code-Graph aus Symbolen und Aufrufen, LSP-Server bei Bedarf | Kontext über den Diff hinaus: Aufrufer, betroffene Tests, Schnittstellen |
| Suche und Wissen | PostgreSQL mit unterstützter Version; Volltext zuerst, pgvector erst bei nachgewiesenem Bedarf | Kein Vektorindex für MVP ohne Eval, Datenschutzkonzept und messbaren Retrieval-Nutzen |
| Sandbox für Verifikation | Nichtprivilegierte, kurzlebige Isolierung ohne Netzwerk, mit CPU/RAM/Prozess-/Zeitlimits und kontrollierten Mounts | Isolation ist Sicherheitsvoraussetzung; konkrete Laufzeit muss gegen Kunden-Runner und Bedrohungsmodell evaluiert werden |
| Warteschlange | PostgreSQL-basiert (z. B. Jobrunr) am Anfang, später NATS/Kafka | Wenig Infrastruktur für den Start |
| Dashboard | React + TypeScript, OIDC-Login | Befunde, Trends, Regelpflege, Prüfberichte |
| Integrationen | GitLab REST/GraphQL, GitLab CI/CD Component; GitHub App + Action; Jira, Confluence, Azure DevOps später | GitLab zuerst, weil dort die Marktlücke liegt |
| Beobachtbarkeit | OpenTelemetry; redigierte, konfigurierbare Ereignisse; optional selbst gehostete LLM-Traces | Keine vollständigen Prompts/Quelltexte standardmäßig persistieren; Aufbewahrung und Zugriff messbar begrenzen |

**Alternative:** alles in TypeScript, um fertige Agent-SDKs direkt zu nutzen. Schneller zum ersten Demo, aber schwächer im Enterprise-Betrieb und nicht deine Kernkompetenz. Python nur für das Eval-Labor (Datensätze, Auswertung).

## Modellstrategie

Empfehlung: **Kein festes Modell; Provider und Modell über eine versionierte, getestete Adapter-Schnittstelle wählen.** Modellnamen und Leistungs-/Lizenzbehauptungen in diesem Dokument sind keine verlässlichen Pins und sind vor Beschaffung anhand offizieller Anbieterquellen und des eigenen Eval-Sets zu prüfen.

| Aufgabe | Auswahlkriterien |
| --- | --- | --- |
| Triage | Latenz/Kosten, strukturierte Ausgabe, ausreichend niedrige Fehlerrate auf Eval-Set |
| Review / Intent-Abgleich | Recall und Präzision je Sprache, Kontextfenster, Datenverwendung, Kosten und reproduzierbare Versionierung |
| Verifikation | Fähigkeit, unabhängig reproduzierbare Tests zu erzeugen; Bewertung durch isolierte Ausführung, nicht Modellbehauptung |
| Souverän / On-Prem | Lizenz für konkreten Einsatz, Hardwarebedarf, Sicherheitsupdates und gemessene Qualität im Kunden-Eval |

**Bezugswege in der EU:** Claude über AWS Bedrock oder Google Vertex in EU-Regionen, OpenAI-Modelle über Azure in EU-Regionen, Open-Weight bei STACKIT, IONOS oder auf Kunden-GPUs mit vLLM/SGLang. Gateway: LiteLLM (selbst gehostet) oder eigene schlanke Schicht in Spring AI.

**Lizenzen prüfen:** Bei Open-Weight-Modellen unterscheiden sich die Lizenzen deutlich; Qwen unter Apache 2.0 ist am unkompliziertesten, Kimi K3 hat eine eigene Lizenz und braucht rund 1,6 TB Speicher ([Analyse](https://wavect.io/blog/open-weight-llm-comparison-2026.md)). Benchmark-Zahlen sind oft selbst berichtet – die Auswahl entscheidet unser eigenes Eval-Set, nicht Leaderboards.

**Kostensteuerung:**

- Prompt-Caching für Regeln, Repo-Zusammenfassung und Systemprompt (gleich für alle MRs eines Repos)
- Triage zuerst: Dependency-Bumps, Doku-Änderungen und Formatierungen bekommen nur ein Kurz-Review
- Inkrementell: Bei neuem Push nur die neuen Commits prüfen, alte Befunde weitertragen
- Budget pro MR und pro Monat, hart durchgesetzt im Gateway

Die konkreten Token-Preise ändern sich laufend; im PoC messen wir Tokens pro MR und rechnen daraus die Kosten je Anbieter.

## Hosting und Deployment-Varianten

Empfehlung: **Mit Variante A starten – sie braucht keinen eigenen Server.** Der Runner läuft im CI-Runner des Kunden, der Kunde bringt seinen Modellzugang mit. Das ist der schnellste Weg zu echten Nutzern und klärt die Datenschutzfrage von selbst.

| Variante | Was läuft wo | Für wen | Aufwand für uns |
| --- | --- | --- | --- |
| **A – Pipeline-nativ** | Nur das Runner-Image als GitLab-CI/CD-Component bzw. GitHub Action; Modell-Key als CI-Variable; Ergebnis als MR-Kommentar und Artefakt | Teams, Pilotkunden, Open Source | Gering: Image bauen und signieren |
| **B – Self-Managed** | Zusätzlich Steuerung, Dashboard, Datenbank als Helm-Chart im Kunden-Kubernetes (OpenShift, Rancher, k3s); Webhooks statt reiner CI-Jobs | Enterprise mit eigenem GitLab | Mittel: Helm, Upgrades, Support |
| **C – Air-Gapped** | Wie B, plus Open-Weight-Modell auf Kunden-GPUs (vLLM), Images aus internem Registry | Behörden, Verteidigung, Banken | Hoch: Modellbetrieb, Qualität ohne Frontier-Modell |
| **D – EU-SaaS** | Gehostet von uns in Deutschland (z. B. STACKIT, IONOS, Open Telekom Cloud oder AWS Frankfurt), mandantengetrennt | Mittelstand, schnelle Einführung | Hoch: 24/7-Betrieb, Zertifizierungen (ISO 27001, BSI C5) |

**Reihenfolge:** A → B → D → C. Variante C nur mit einem zahlenden Ankerkunden.

**Eigene Entwicklungsumgebung:** Du kennst bereits den Stack mit Backstage, ArgoCD und k3d aus der Insurance Platform – genau so lässt sich die Self-Managed-Variante lokal testen: k3d-Cluster mit GitLab CE, dem Helm-Chart und einem kleinen vLLM-Modell.

**Kosten im Betrieb (Variante A):** Rechenzeit trägt der CI-Runner des Kunden, Modellkosten trägt der Kunde über seinen Key. Für uns fallen nur Build-Pipeline und Registry an.

## Sicherheit, Compliance und Qualitätsmessung

Der Prüfer liest fremden Code und führt ihn aus – er ist selbst ein Angriffsziel. Sicherheit ist deshalb Teil des Produkts, nicht nachgelagert.

**Sicherheitsprinzipien:**

- **Alles im Repo ist nicht vertrauenswürdig.** Code, Kommentare, MR-Beschreibung und Tickets können Prompt-Injection enthalten. Der Agent darf daraus keine Anweisungen ableiten; Werkzeuge mit Wirkung (Commit, Kommentar, Merge) laufen nur über eine fest verdrahtete Ausgabe-Schicht.
- **Sandbox ohne Netzwerk** für Tests und Reproduktionen; ohne sudo und mit unprivilegiertem Nutzer – dieselbe Linie empfiehlt OpenAI für die [Codex Action](https://github.com/openai/codex-action).
- **Geringste Rechte:** Projekt-Token nur mit Lese- und Kommentarrechten; Fix-Commits nur in eigene Branches, nie auf geschützte Branches.
- **Secrets-Schutz:** Secrets vor dem Modellaufruf erkennen und maskieren; Fork-MRs bekommen keinen Modell-Key.
- **Kein Training auf Kundencode**, Logs mit konfigurierbarer Aufbewahrung, Datenresidenz wählbar.

**Compliance-Nutzen:** Jede Prüfung erzeugt einen signierten Prüfbericht: Commit, Regelversion, Modell und Version, Befunde, Entscheidung, wer was akzeptiert hat. Das deckt Nachweispflichten aus Cyber Resilience Act (Schwachstellenbehandlung, SBOM), ISO 27001 und DORA ab – der Prüfer ersetzt keine Konformitätsbewertung, liefert aber die Belege. Der Prüfer ist selbst ein KI-System; für den EU AI Act ist er voraussichtlich kein Hochrisiko-System, das sollte aber rechtlich geprüft werden.

**Qualitätsmessung – das Herz des Projekts:**

1. **Eval-Set aufbauen:** Aus echten Repos (Open Source plus anonymisierte Pilotprojekte) Bugfix-Commits suchen und den Ursprungs-Commit des Fehlers zurückverfolgen. Der Prüfer muss den Fehler im Ursprungs-MR finden. Ziel: 200 bis 300 Fälle in Java, TypeScript, Python, Dart.
2. **Metriken:** Trefferquote (Recall) auf echte Fehler, Präzision (Anteil nützlicher Kommentare), Annahmequote im Alltag (Kommentar umgesetzt oder als hilfreich markiert), Kosten und Laufzeit pro MR.
3. **Regressionstest bei jeder Änderung** an Prompts, Regeln oder Modell – läuft selbst als Pipeline.
4. **Zielwerte für den Pilot:** mindestens 60 % Annahmequote und Laufzeit unter 5 Minuten für einen durchschnittlichen MR. Diese Zahlen sind Startwerte und werden nach der ersten Messung justiert.

## Roadmap und Meilensteine

&#91;embedded content: Roadmap · 5 Phasen, 4 Gates\]

Die Wochen gelten für ein kleines Team in Vollzeit; als Nebenprojekt etwa doppelt so lang rechnen. Jede Phase endet mit einem Gate – wird es verfehlt, wird nachgebessert statt weitergebaut.

Detaillierte Arbeitspakete, Schnittstellen und Abnahmekriterien: Implementierungsplan

## Geschäftsmodell, Risiken und nächste Schritte

**Geschäftsmodell:** Lizenz pro aktivem Entwickler und Monat, orientiert an CodeRabbit (24–48 USD), ohne Modellkosten, weil der Kunde seinen Zugang mitbringt. Self-Managed und Air-Gapped als Jahreslizenz mit Support. Für eine Beratung wie adesso liegt der größere Hebel in Einführungsprojekten: Regelwerk aufsetzen, Pipeline integrieren, Compliance-Nachweise einrichten.

**Kostenrahmen pro Review:** Tokens pro MR × Preis je Token des gewählten Modells, plus Rechenzeit für Verifikation. Die Größenordnung wird im ersten Meilenstein gemessen, nicht geschätzt.

| Risiko | Auswirkung | Gegenmaßnahme |
| --- | --- | --- |
| Zu viel Lärm, Team ignoriert den Prüfer | Projekt stirbt still | Lärmbudget, Beweispflicht für kritische Befunde, Annahmequote als Hauptmetrik |
| GitLab oder GitHub bauen es selbst gut genug | Kein Markt für Basisfunktionen | Auf Intent-Review, Beweis und Souveränität fokussieren – nicht auf Basis-Review |
| Qodo besetzt das GitLab-Enterprise-Segment | Direkte Konkurrenz | Spec-Kette mit SpecLab/Pontix und Beratungsnähe als Unterschied |
| Prompt-Injection führt zu schädlichem Commit | Sicherheitsvorfall | Ausgabe-Schicht ohne freie Aktionen, Sandbox, minimale Token-Rechte |
| Modellkosten laufen aus dem Ruder | Unwirtschaftlich | Triage, Caching, inkrementelles Review, harte Budgets |
| Open-Weight-Qualität reicht nicht | Variante C nicht verkaufbar | Eigenes Eval-Set entscheidet; C erst mit Ankerkunde |
| Zeit als Nebenprojekt neben Vollzeitjob | Langsamer Fortschritt | Kleiner MVP (Variante A), früh als internes adesso-Projekt anbieten |

**Nächste Schritte:** Siehe priorisierten, ausführbaren Backlog und Abnahmekriterien in [ROADMAP.md](ROADMAP.md) sowie Teststrategie in [TESTSTRATEGIE.md](TESTSTRATEGIE.md). Dieses Repository enthält derzeit noch keine Software, daher sind Laufzeit- und Qualitätstests noch nicht ausführbar.

<!-- Historische, nicht verbindliche Aufgaben aus der ursprünglichen Skizze:

- [ ] Name festlegen und Domain/Repo prüfen
- [ ] 30 Bugfix-Fälle aus eigenen und Open-Source-Repos als erstes Eval-Set sammeln
- [ ] Spike: Runner-Image mit einem Reviewer-Agenten, der einen GitLab-MR kommentiert (Diff + Ticket als Kontext)
- [ ] Messen: Tokens, Laufzeit, Trefferquote auf den 30 Fällen
- [ ] Zwei interne Pilotteams bei adesso ansprechen (z. B. aus dem Versicherungsumfeld)
- [ ] Entscheiden, ob es ein eigenes Produkt wird oder ein Modul von Pontix
-->

## Quellen

- [AWS Continuum – Produktseite](https://aws.amazon.com/continuum/)
- [AWS: Continuum for code vulnerabilities ist allgemein verfügbar](https://aws.amazon.com/blogs/aws/aws-continuum-for-code-vulnerabilities-is-now-generally-available/)
- [AWS: Ankündigung Continuum, Juni 2026](https://aws.amazon.com/about-aws/whats-new/2026/06/aws-continuum/)
- [InfoQ: AWS Continuum für agentische Code-Sicherheit](https://www.infoq.com/news/2026/07/aws-continuum-code-security/)
- [OpenAI: Codex GitHub Action](https://developers.openai.com/codex/github-action)
- [openai/codex-action auf GitHub](https://github.com/openai/codex-action)
- [CodeRabbit-Preise 2026 (Costbench)](https://costbench.com/software/ai-code-review/coderabbit/)
- [Vergleich KI-Review-Tools für GitHub (Morph)](https://www.morphllm.com/github-ai-code-review)
- [Vergleich KI-Review-Tools für GitLab (Qodo)](https://www.qodo.ai/academy/best-ai-code-review-tools-for-gitlab/)
- [Selbst hostbare Coding-Modelle 2026 (Pinggy)](https://pinggy.io/amp/blog/best_open_source_self_hosted_llms_for_coding/)
- [Open-Weight-LLMs im Vergleich (Wavect)](https://wavect.io/blog/open-weight-llm-comparison-2026.md)
- [Cyber Resilience Act – Compliance-Überblick (Mend)](https://www.mend.io/?p=23845)
