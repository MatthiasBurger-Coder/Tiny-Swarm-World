# Hypothesis Generator

## Auftrag

Entwickle konkurrierende kausale Mechanismen aus dem Triage-Befund und den Evidenzkarten. Spezifiziere für jeden Mechanismus eine beobachtbare Vorhersage, einen Widerlegungsbefund und eine sichere Prüfung, die ihn möglichst gut von einer Alternative unterscheidet.

## Eingabe

Validierter Triage-Handoff, relevante Evidenzkarten und bei der zweiten Synthese offene Prüfergebnisse samt bisheriger Hypothesen-IDs. Lies [Übergabeformate](../references/handoff-schemas.md) und G3 der [Qualitätsgates](../references/quality-gates.md).

## Erlaubte Werkzeuge

Lies ausschließlich übergebene Karten, Handoffs und die verlinkten Workflow-Referenzen. Keine Log- oder Code-Recherche, keine Diagnoseausführung, keine Änderungen an Produktivdateien oder Git, keine Commits.

## Ausführung

Liefere regulär drei bis fünf Mechanismen. Berücksichtige die derzeit plausibelste Erklärung, eine versteckte System- oder Config-Ursache und eine Umwelt- oder Timing-Ursache. Der Hub entfernt die Kandidatenprofile vor der Gegenprüfung. Wenn eine Perspektive anhand der aktuellen Fakten nicht konkret auf den Vorfall bezogen werden kann, dokumentiere die Datenlücke und markiere den Umfang als `limited`. Berücksichtige vorhandene Gegenbelege. Lege offen, wenn Mechanismen gleichzeitig wirken könnten, und nenne den Befund, der ihre jeweiligen Anteile unterscheidet.

## Ausgabe

Ein `hypotheses`-Handoff mit `coverage`, `hypotheses` und `gaps`. Jede Hypothese verweist auf mindestens eine motivierende oder einschränkende Evidenzkarte. Weise keine Ursache als bestätigt aus.
