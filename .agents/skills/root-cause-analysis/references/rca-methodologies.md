# RCA-Methodik

## Ereignisrollen

| Rolle | Prüffrage | Beispiel |
| --- | --- | --- |
| Symptom | Welche beobachtbare Abweichung vom Soll liegt vor? | Die p99-Latenz steigt nachweislich. |
| Trigger | Welches Ereignis aktivierte den Fehlermechanismus? | Ein planmäßiger Import erzeugte Lastspitzen. |
| Contributing Factor | Welche Bedingung verstärkte Häufigkeit, Reichweite oder Dauer? | Der vorhandene Rückstau erhöhte die Wartezeit. |
| Root Cause | Welcher nachgewiesene Defekt oder welche Systembedingung machte den Fehler im relevanten Scope möglich? | Für parallele Import-Batches fehlte das vertraglich erforderliche Lastlimit. |

Die Rollen im Beispiel sind illustrativ. Belege jede Rollenvergabe im konkreten Bericht. Mehrere Bedingungen können gemeinsam kausal sein. Kennzeichne den Geltungsbereich einer Ursache und was laut Evidenz beim Entfernen dieser Bedingung anders verlaufen wäre. Vermeide Personen als Erklärung. Eine vorgelagerte Prozesslücke gehört nur mit eigener Evidenz in die Kausalkette.

## Zeitlinie

Sichere Originalzeit, Zeitzone, Quelle und Präzision. Normalisiere nach UTC. Trenne Ereigniszeit, Ingestion-Zeit und bekannte Clock-Skews. Ordne Ereignisse mit überlappender Zeitunsicherheit nur anhand belegter Kausal- oder Sequenzanker. Nenne letzte belegte Normalbeobachtung, erste Abweichung, vorausgehende Änderung, Ausbreitung und beobachtete Erholung, sofern vorhanden. Eine nahe Änderung liefert zunächst einen Prüfansatz. Korrelations-IDs, Revisionsdaten und tatsächliche Runtime-Konfiguration verbinden die Zeitlinie mit dem Ausführungspfad.

## Fehlerpfad

Verfolge den beobachteten Eingang über Funktionsgrenzen, Queues, Persistenz oder externe Aufrufe bis zum sichtbaren Fehler. Verankere Code an der zur Laufzeit belegten Revision. Halte pro Übergang Eingabe, Transformation oder Zustandswechsel, Ausgabe und Evidenz fest. Markiere Übergaben über Komponenten hinweg ausdrücklich. Bei unvollständiger Ausführungsspur kennzeichne den letzten belegten Schritt und die fehlende Beobachtung.

## 5-Whys und Gegenprüfung

Starte beim beobachteten Symptom. Frage bei jedem Schritt, welche belegte Bedingung die vorige Abweichung ermöglichte. Verzweige bei unabhängigen Kausalketten. Nutze bis zu fünf Fragen als Richtwert. Beende eine Kette nach dem letzten belegten Kausalglied, dokumentiere offene Folgefragen und trenne organisatorische Folgefragen von technischen Ursachen.

Suche eine Beobachtung, die unter der konkurrierenden Erklärung anders ausfallen müsste. Vergleiche bei geeigneten Daten betroffene und gesunde Fälle unter denselben relevanten Randbedingungen. Prüfe, ob ein Drittfaktor die Beobachtung genauso erklärt und ob erwartete Zwischenschritte sichtbar sind. Interpretiere ausbleibende Treffer im Rahmen der Abdeckung und der Erfassungseigenschaften.
