# Qualitätsgates

Der Hub prüft jedes Gate anhand validierter Handoffs. Vermerke bei einem nicht bestandenen Gate den konkreten Blocker und die kleinste belastbare Erhebung. Begrenze Nacharbeit und Wiederholungen nach [State Machine](../SKILL.md#state-machine).

## G1 – Triage & Scope

- Das Ist ist durch eine Karte belegt, die das berichtete oder tatsächlich beobachtete Symptom überprüfbar kennzeichnet. Soll und Auswirkungen sind belegt oder als offen erfasst. Die Nutzerbeschreibung darf als Quelle für das berichtete Symptom dienen.
- Zeitgrenzen sind mit Herkunft, Zeitzone und Präzision versehen. `exact` und `bounded` erfordern beide Grenzen samt Evidenz. `unknown` erlaubt einzelne belegte Anker. Breite Erhebungen benötigen einen konkreten Filter wie Build, Trace, Request oder Komponentenrevision.
- Betroffene und ausgeschlossene Komponenten, bekannte Umgebung, Revision und Reproduktionsstatus sind nachvollziehbar. Ausgeführte Reproduktionsversuche brauchen Evidenz. Offene Informationen mit Einfluss auf die Untersuchung erscheinen in `gaps`.

## G2 – Evidenz

- Jede Karte enthält konkreten Locator, reproduzierbaren Zugriff und kurze redigierte Beobachtung. Die Quelle passt zur behaupteten Umgebung und Revision. Abweichungen werden sichtbar gehalten.
- Jede Spur hat dokumentierte Abdeckung. `complete` bedeutet, dass die zugewiesene Spur und ihre festgelegten Filter vollständig untersucht wurden. `partial` und `blocked` erfordern mindestens eine Lücke. Auch als irrelevant ausgeschlossene Spuren erhalten im Zustand eine Begründung.
- Der Hub kann Evidenz für jede Aussage auflösen und Widersprüche erkennen. Eine leere Ergebnismenge ist nur mit dokumentierter Abdeckung und benanntem erwartetem Treffer aussagekräftig.

## G3 – Hypothesen

- Regulär drei bis fünf unterscheidbare Mechanismen einschließlich plausibelster, System-/Config- und Umwelt-/Timing-Erklärung. Jeder Mechanismus benennt Evidenzbasis, Vorhersage, Widerlegungskriterium und unterscheidende Prüfung.
- `limited` erfordert eine dokumentierte Datenlücke und erlaubt weniger als drei Hypothesen. Für den Eintritt in Phase 4 müssen mindestens zwei unterscheidbare aktive Mechanismen vorliegen. Fällt in Runde 2 nur noch ein Kandidat unter die aktive Prüfung, genügt ein bereits belegbar widerlegter Konkurrent im Register für dieses Gate, sofern die neue Prüfung die verbleibende Kausallücke diskriminiert.
- Der Verifier erhält die Hypothesen in ID-Reihenfolge ohne Profile oder sprachliche Prioritätsmarker. Der Original-Handoff bleibt im Register und wird vollständig validiert. Der Hub übergibt die bereinigten Hypothesen als Eingabe, außerhalb des Worker-Ausgabeschemas.

## G4 – Falsifizierung und Konfidenz

Pro aktiver Hypothese genau ein Prüfdatensatz. Stütze Disposition und Konfidenz auf Prüfbelege aus dem Vorfallsumfang. Führe für nicht ausgeführte Gegenprüfungen konkrete fehlende Evidenz auf. In `tests` gehören nur Prüfungen, die für das Widerlegungskriterium relevant sind.

| Konfidenz | Mindestanforderung |
| --- | --- |
| BESTÄTIGT | Eine unabhängige Gegenprüfung führte einen geeigneten Widerlegungstest aus und fand keinen Widerlegungsbefund. Positive Evidenz belegt jedes Kausalglied, konsistente zeitliche Reihenfolge und Übereinstimmung mit Umgebung, Revision und Fehlerbild. Eine unterscheidende Beobachtung oder ein geeigneter Vergleich schließt die relevanten konkurrierenden Erklärungen für diesen Kausalpfad aus oder belegt ihre jeweilige Mitwirkung. |
| WAHRSCHEINLICH | Eine konkrete Beobachtung stützt den Mechanismus und mindestens ein unterscheidender Befund passt zur Vorhersage. Eine kausale Lücke, ein Confounder, ein fehlender geeigneter Gegenversuch oder eine fehlende unabhängige Gegenprüfung verhindert die Bestätigung. Nenne die begrenzende Evidenzlücke. |
| UNBESTÄTIGT / MEHR DATEN NÖTIG | Die vorhandenen Befunde reichen für eine positive Einordnung nicht aus. Bei einer belegten Widerlegung ist `refuted` mit Gegenbeleg verbindlich. Mehr Daten sind in diesem Fall nur für die verbleibende Ursachenfrage erforderlich. |

Eine bestandene Gegenprüfung allein genügt für keine Bestätigung. Nutze für `confirmed` ausschließlich Pfade mit unabhängiger Gegenprüfung und positiver Kausalevidenz, die gemeinsam den vereinbarten Fehlerumfang abdecken. Ein bestätigter Teilpfad kann neben offenen Teilpfaden stehen. Widersprüche in einer späteren Runde werden vor der Berichtsfreigabe aufgelöst oder senken die Konfidenz.

## G5 – Abschlussbericht

- Der Bericht folgt dem [Template](report-template.md). Jede Sachbehauptung verweist auf mindestens eine aufgeführte Evidenz-ID. Zeitlinie, Pfad, 5-Whys und Konfidenzen stimmen mit Triage und Prüfhistorie überein.
- Jede Hypothesen-ID erscheint genau einmal in der Übersicht. Bei geänderten Befunden gilt die neueste einschlägige gültige Prüfung. Gib frühere entscheidende Gegenbelege und den Grund für eine Neueinordnung im Verlauf wieder. `superseded` benötigt die ersetzende ID und die begründende Evidenz oder Lücke.
- Fix- und Präventionsoptionen sind benannt, priorisiert und ihren Kausalgliedern zugeordnet. Jede Option enthält ein Prüfverfahren, ein Erfolgskriterium und das wesentliche Risiko. Offene Ursachen erlauben konditionale Optionen.
- Bei `inconclusive` benennt der Bericht den Circuit Breaker oder konkreten Blocker. Jede entscheidende offene Frage enthält die benötigte exakte Leseabfrage oder das präzise zu beschaffende Artefakt samt Zugriffsvoraussetzung, Zeitfenster, Filtern und erwartetem Entscheidungskriterium.
- Der Hub darf für fehlende Rollenübergaben einen ergebnisoffenen Bericht aus dem validierten Stand rendern. Formatkorrekturen, Berichtserstellung und Nachfragen nach fehlender Autorisierung starten keine weitere Verifizierungsrunde.
