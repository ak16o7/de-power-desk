# Methodik

Ergänzt die Abschnitte „Quellen & Methodik“ auf der Seite.

## Day-Ahead-Prognose

Die Day-Ahead-Prognose für Wind und Solar (ENTSO-E A69, Prozess A01) ist die Prognose der Netzbetreiber für den Folgetag, veröffentlicht bis 18:00 am Vortag. Die Day-Ahead-Auktion schließt um 12:00. Für einzelne Regelzonen sind Prognosestände vor der Auktion dokumentiert: TenneT Wind 8:00, 50Hertz Wind und Solar 9:00 (Angaben der Netzbetreiber). Für die übrigen Prognosen ist der genaue Stand nicht verifiziert. Die Lastprognose (A65) muss laut Verordnung (EU) 543/2013 spätestens zwei Stunden vor Schluss der Day-Ahead-Auktion veröffentlicht sein.

Damit ist die Day-Ahead-Prognose eine etablierte, frei verfügbare Referenz für die ursprüngliche Day-Ahead-Erwartung, jedoch kein Abbild des tatsächlich gehandelten Marktkonsenses.

Spätere Stände: A40 ist der feste Stand von 08:00 am Liefertag, A18 die laufend aktualisierte Prognose.

## Datenquellen und Grenzen

- **EE, Last:** DE Member State (10Y1001A1001A83F). A75/A16 Ist, A69 A01/A40/A18, A65 A16/A01. Residuallast = Last − Solar − Wind; Biomasse und Laufwasser zählen nicht dazu. Hängt die Summe an einer Regelzone, kommen dieselben Dokumente je Regelzone hinzu (50Hertz, Amprion, TenneT, TransnetBW), siehe [Changelog 5.9.0](../CHANGELOG.md).
- **Grenzen:** DE-LU gegenüber 11 Nachbarn. A11 physisch, A09 A01 (DA) und A09 A05 (Gesamt). Eine Summe wird nur gebildet, wenn alle Grenzen zur selben Viertelstunde Daten haben.
- **Kraftwerke:** A80 und A77 für DE-LU, FR, NL, BE; die neueste Revision zählt, Stornierungen werden entfernt, pro Einheit gilt die größte Einschränkung. Die Veränderung über 24 h vergleicht beide Zeitpunkte mit dem heutigen Wissensstand. „Neu oder geändert“ richtet sich nach dem `createdDateTime` der Meldung.
- **Regelenergie:** A86 = Bilanz D nach TR 17.1.H (DDD v3r4: D > 0 Überschuss, D < 0 Defizit), nur businessType A19; `flowDirection` A01 = Überschuss, A02 = Defizit, A03 = ausgeglichen. Das Vorzeichen wurde zusätzlich an Live-Daten vom 22.09.2026 geprüft (r = −0,65 mit dem Netto-aFRR-Abruf; negativ heißt kurz). reBAP am selben Tag ist vorläufig. Beim NRV-Saldo gilt die deutsche Konvention: positiv heißt Unterdeckung. Die Anbindung an netztransparenz.de folgt der offiziellen API-Dokumentation (v1.14) und erkennt die URL-Form selbst. `scripts/ntp_check.py` prüft den Zugang, siehe DEPLOY-RENDER.md.
- Fehlende Daten werden nie als 0 dargestellt. Historische ENTSO-E-Daten können revidiert werden.

## Systemlage live

Die Box über dem Systembilanz-Chart lädt alle 30 Sekunden den NRV-Saldo je Minute von netztransparenz.de (`NrvSaldo/nrvSaldoMinute/Betrieblich`). Ein Minutenwert erscheint etwa 2 Minuten nach seinem Ende. Werte zwischen −500 und +500 MW veröffentlichen die Netzbetreiber nur als „-“; die Box zeigt sie grau und das Modell rechnet sie als 0.

Gezeigt wird die nächste Viertelstunde, die innerhalb einer Regelzone noch handelbar ist (Handelsschluss 5 Minuten vor Lieferbeginn). Zwischen Regelzonen schließt der Handel 30 Minuten vorher; dafür hat das Modell keine Aussagekraft.

Modell: eine logistische Regression je Vorlauf k (Minuten vom Ende des neuesten Minutenwerts bis zum Lieferbeginn, k = 7 bis 22). Eingänge: neuester Minutenwert, Mittel der letzten 3 und 10 Minuten (je /500 MW), Zahl der Minuten über minus unter 500 MW unter den letzten 3, Viertelstunde in der Stunde, Tageszeit (sin/cos, UTC). Ziel: NRV-Saldo der Viertelstunde > 0 (kurz). Eine Richtung erscheint ab 75 % Wahrscheinlichkeit. Fehlt einer der letzten 10 Minutenwerte, zeigt die Box keine Wahrscheinlichkeit.

Trainiert auf 04.10.–02.12.2026, Test auf dem letzten Drittel (1913 Viertelstunden):

| Vorlauf k | Richtung richtig | Signal in | davon richtig |
|---:|---:|---:|---:|
| 7 (Handelsschluss) | 63 % | 25 % | 80 % |
| 10 | 60 % | 14 % | 80 % |
| 12 | 60 % | 7 % | 78 % |
| 17 | 59 % | 3 % | 81 % |
| 22 | 59 % | 1 % | 67 % |

„Immer kurz“ liegt im Testzeitraum bei 59 %. Die Viertelstundenwerte des NRV-Saldos verbessern die Vorhersage nicht. Die Trefferquote in der Box zählt nur Viertelstunden nach dem Trainingszeitraum (höchstens 7 Tage, Viertelstundenwerte `NRVSaldo/Betrieblich`, Entscheidung bei k = 7). Neu anpassen: `scripts/nrv_direction_fit.py`.

Die Box beschreibt die Systemlage und ist keine Handelsempfehlung. Bewusste Bilanzkreisabweichungen sind in Deutschland unzulässig.

## Signale

Die Markierung „bullish/bearish“ ist eine einfache Heuristik: EE-Abweichung ab ±300 MW, Residuallast ab ±500 MW, Kraftwerks-Δ ab ±300 MW. Sie ist keine Handelsempfehlung.
