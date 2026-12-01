# Methodik

Was der Desk woher holt und wie er rechnet. Die kurzen Fassungen stehen auf der Seite unter „Quellen & Methodik“ je Panel; Messungen und Prüfungen je Version im [Changelog](../CHANGELOG.md).

## Day-Ahead-Prognose

Die Day-Ahead-Prognose für Wind und Solar (ENTSO-E A69, Prozess A01) ist die Prognose der vier Übertragungsnetzbetreiber für den Folgetag. Sie wird bis 18:00 am Vortag veröffentlicht, also nach der Day-Ahead-Auktion (12:00). Bei Wind ist es ein Stand von vor der Auktion: TenneT 08:00, 50Hertz 09:00 (Angaben der Netzbetreiber). Für Solar und für Amprion und TransnetBW nennen die Netzbetreiber keinen Stand. Die Lastprognose (A65) muss laut Verordnung (EU) 543/2013 spätestens zwei Stunden vor Schluss der Day-Ahead-Auktion veröffentlicht sein. Damit ist die Day-Ahead-Prognose die beste frei verfügbare Näherung für die Erwartung zur Auktion, nicht der Marktkonsens, mit dem gehandelt wurde.

Spätere Stände: A40 ist der feste Stand von 08:00 am Liefertag, A18 die laufend aktualisierte Prognose.

## Datenquellen und Grenzen

- **EE, Last:** DE Member State (10Y1001A1001A83F). A75/A16 Ist, A69 A01/A40/A18, A65 A16/A01. Residuallast = Last − Solar − Wind; Biomasse und Laufwasser zählen nicht dazu. Hängt die Summe an einer Regelzone, kommen dieselben Dokumente je Regelzone hinzu (50Hertz, Amprion, TenneT, TransnetBW), siehe [Changelog 5.9.0](../CHANGELOG.md).
- **Grenzen:** DE-LU gegenüber 11 Nachbarn. A11 physisch, A09 A01 (DA) und A09 A05 (Gesamt). Eine Summe wird nur gebildet, wenn alle Grenzen zur selben Viertelstunde Daten haben.
- **Kraftwerke:** A80 und A77 für DE-LU, FR, NL, BE; die neueste Revision zählt, Stornierungen werden entfernt, pro Einheit gilt die größte Einschränkung. Die Veränderung über 24 h vergleicht beide Zeitpunkte mit dem heutigen Wissensstand. „Neu oder geändert“ richtet sich nach dem `createdDateTime` der Meldung.
- **Regelenergie:** A86 = Bilanz D nach TR 17.1.H (DDD v3r4: D > 0 Überschuss, D < 0 Defizit), nur businessType A19; `flowDirection` A01 = Überschuss, A02 = Defizit, A03 = ausgeglichen. Das Vorzeichen wurde zusätzlich an Live-Daten vom 22.09.2026 geprüft (r = −0,65 mit dem Netto-aFRR-Abruf; negativ heißt kurz). reBAP am selben Tag ist vorläufig. Beim NRV-Saldo gilt die deutsche Konvention: positiv heißt Unterdeckung. Die Anbindung an netztransparenz.de folgt der offiziellen API-Dokumentation (v1.14) und erkennt die URL-Form selbst. `scripts/ntp_check.py` prüft den Zugang, siehe DEPLOY-RENDER.md.
- Fehlende Daten werden nie als 0 dargestellt. Historische ENTSO-E-Daten können revidiert werden.

## Signale

Die Markierung „bullish/bearish“ ist eine einfache Heuristik: EE-Abweichung ab ±300 MW, Residuallast ab ±500 MW, Kraftwerks-Δ ab ±300 MW. Sie ist keine Handelsempfehlung.
