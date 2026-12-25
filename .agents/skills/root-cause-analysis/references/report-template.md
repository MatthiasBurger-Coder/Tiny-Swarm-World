# Verbindliches RCA-Berichtsformat

Verwende die folgenden Überschriften in der angegebenen Reihenfolge. Der Titel lautet bei bestätigtem Abschluss „RCA Report“ und bei ergebnisoffenem Abschluss „Inconclusive RCA Report“. Ergänze Vorfall-ID und Gegenstand im Titel. Schreibe Tatsachen mit Referenz in der Form `[E-…]`. Verwende `[G-…]` für offene Fragen und `H-…` für Hypothesen. Wo keine Daten oder Optionen vorliegen, nenne den konkreten Grund und den zugehörigen Prüfpunkt. Verzichte auf leere Tabellenzeilen.

## Ergebnis und Umfang

Gib wichtigste Ursache oder offenen Beweisstand, betroffenen Scope, erwartetes und beobachtetes Verhalten, Auswirkungen, Untersuchungszeitraum, Umgebung und relevante Revision an. Nenne Anzahl begonnener Verifizierungsrunden, Reproduktionsstatus und ob die Gegenprüfung unabhängig erfolgte. Begrenze bestätigte Teilbefunde auf ihre nachgewiesene Abdeckung.

Include the [stop-gate decision](../SKILL.md#stop-gate--loop-breaker) here, including any ordered operator checklist.

## Zeitlinie

Pro Ereignis eine Tabellenzeile mit `Zeit (UTC)` | `Ereignis` | `Komponente` | `Evidenz`. Kennzeichne unsichere Zeiten, Zeitintervalle und Reihenfolgen. Nenne den letzten belegten Normalzustand und das erste feststellbare Symptom, soweit verfügbar.

## Fehlerpfad und kausale Kette

Nummeriere Call-/Dataflow-Übergänge mit Ausgangspunkt, Ziel, Eingabe oder Zustandsänderung, beobachteter Wirkung und Evidenz. Ordne Symptom, Trigger, beitragende Faktoren und Grundursache mit ihrer Geltungsgrenze ein. Führe offene oder nicht belegbare Übergänge mit Lücken-ID auf.

## Hypothesen und Falsifizierung

Pro Hypothese eine Tabellenzeile mit `ID und Mechanismus` | `Gegenprüfung und Runde` | `Disposition` | `Konfidenz` | `Evidenz oder Lücke`. Führe stützende Befunde, relevante Gegenevidenz, widerlegte und ersetzte Hypothesen sowie blockierte Versuche auf. Vermerke die konkreten Einschränkungen der Prüfmethode. Bei fehlenden Hypothesen beschreibe den Hinderungsgrund.

## 5-Whys

Formuliere pro Kausalpfad eine geordnete Reihe aus Warum-Frage, belegter Antwort und Evidenz. Führe Verzweigungen nur bei eigenen Ursachenpfaden auf. Schließe bei einer Evidenzgrenze mit der offenen Frage und ihrer Lücken-ID.

## Priorisierte Korrektur- und Präventionsoptionen

Pro Option eine Tabellenzeile mit `Priorität und Typ` | `Vorschlag` | `Ziel in der Kausalkette` | `Risiko` | `Validierung und Erfolgskriterium`. Priorisiere die direkt wirksamen, risikoarmen Schritte. Berücksichtige Prävention oder frühere Erkennung für belegte Mechanismen. Kennzeichne konditionale Optionen und benenne den vorher erforderlichen Nachweis.

## Evidenzregister und Reproduktion

Führe jede zitierte Evidenz-ID mit Quelle, exaktem Locator, kurzem bereinigtem Ausschnitt und Abfrage oder Zugriffspfad auf. Halte für eine beobachtete Reproduktion Voraussetzungen, Revision, Eingabe, Ablauf und beobachtetes Soll-Ist-Ergebnis fest. Für eine Analyse anhand bestehender Artefakte genügen die belegten Schritte zum Nachvollziehen der relevanten Beobachtungen.

## Offene Erhebungen

Sortiere nach Informationsgewinn für den offenen Fehlerpfad. Gib pro Lücke ID, Zielhypothese, exakten lesenden Befehl oder Query, erwarteten Befund und die Entscheidung bei einem Gegenbefund an. Bei unbekanntem Zugriff beschreibe stattdessen das konkret benötigte Log, die Quelle, Identifikatoren, Zeitgrenzen und Filter, geforderte Felder und die fehlende Voraussetzung. Bei `inconclusive` nenne hier den Stop-Grund. Wenn keine entscheidungsrelevante Erhebung offen ist, dokumentiere die Abdeckung, die diesen Abschluss trägt.
