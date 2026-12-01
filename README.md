# DE Power Desk v5.9

Ein Intraday-Dashboard für den deutschen Strommarkt auf Basis von ENTSO-E-Daten, optional ergänzt um netztransparenz.de. Es läuft mit FastAPI und lokal gebündeltem Plotly und wird auf Render mit Docker betrieben.

Demo Website: https://de-power-desk.onrender.com/

<img width="2786" height="1552" alt="image" src="https://github.com/user-attachments/assets/89411190-e6d4-463b-a0b5-11d1e287e24c" />

## Die sechs Signale auf einen Blick

| Kachel | Was sie zeigt | Warum es zählt |
|---|---|---|
| **EE-Ist vs. DA-Prognose** | Solar + Wind (Ist) minus DA-Prognose (A01), aufgeteilt nach Solar, Onshore und Offshore; zusätzlich Ist minus ID-Stand von 08:00 | Die DA-Prognose ist das, was die Auktion eingepreist hat. Die Basis bleibt den ganzen Tag gleich. |
| **EE-Revision nächste 4 h** | Laufende Prognose (A18) minus DA für die kommenden 4 Stunden, dazu der Durchschnitt für den Rest des Tages | Das einzige vorausschauende Signal auf der Seite |
| **Residuallast vs. DA** | (Last − EE) Ist minus (Last − EE) DA, dazu der Lastprognosefehler | Zeigt, was konventionelle Kraftwerke und Importe zusätzlich decken müssen |
| **Netto-Import** | Physischer Fluss, DA-Fahrplan, Gesamtfahrplan (A09/A05). Intraday-XB = Gesamt − DA, Phys. − Fahrplan = physisch − Gesamt | Trennt grenzüberschreitenden Intraday-Handel vom Rest. In der Summe über alle Grenzen ist „Phys. − Fahrplan“ kein Ringfluss (der hebt sich auf), sondern vor allem Regelenergie-Austausch und Redispatch. Leitungen, die den ganzen Tag 0 MW führen, werden markiert. |
| **Kraftwerke DE** | Nicht verfügbare Leistung in DE-LU, davon ungeplant, Veränderung zum gleichen Zeitpunkt gestern, neue oder geänderte Meldungen der letzten 24 h | Die Veränderung und neue Meldungen sind das Signal, nicht der absolute Bestand |
| **Systembilanz / reBAP** | Systembilanz in MW (+ lang, − kurz; NRV-Saldo von netztransparenz.de), reBAP (am Liefertag der Schätzer, nach etwa zwei Wochen abgerechnet) neben dem Day-Ahead-Preis, aFRR/mFRR; ohne netztransparenz-Zugang ENTSO-E A86/A85 | Ob das System gerade kurz oder lang ist |

Die Markierung „bullish/bearish“ ist eine einfache Desk-Heuristik: EE-Abweichung ab ±300 MW, Residuallast ab ±500 MW, Kraftwerks-Δ ab ±300 MW. Sie ist keine Handelsempfehlung.

## v5.9.3: Day-Ahead-Prognose genau beschrieben

Die Methodik sagte: „Prognose vom Vortag, 18:00 – das, was die Day-Ahead-Auktion eingepreist hat.“ Beides stimmte so nicht. 18:00 ist der Veröffentlichungsschluss (SMARD: „by 6pm each day“), nicht der Prognosestand; die Auktion schließt um 12:00. Nach Angaben der Netzbetreiber ist die Windprognose aber ein Stand von vor der Auktion: TenneT „estimated at 8 a.m. … published daily at 6 p.m.“, 50Hertz „those of 09:00 hrs the previous day … publication … at 18:00 hrs“. Für Solar und für Amprion und TransnetBW war kein Stand zu finden. Die Last-Prognose (A65) muss laut Verordnung (EU) 543/2013 spätestens zwei Stunden vor Schluss der Day-Ahead-Auktion veröffentlicht sein. Neu: „veröffentlicht bis 18:00, bei Wind Stand vor der Auktion; beste frei verfügbare Näherung für die Erwartung zur Auktion, nicht der Marktkonsens“. An den Daten ändert sich nichts.

## v5.9.2: Physikalische Grenzflüsse alle 2 Minuten

- Der Grenzfluss-Job läuft alle 2 statt 4 Minuten. Die physikalischen Flüsse (A11, 22 Abrufe) kommen bei jedem Lauf, die Gesamtfahrpläne (A09 A05) bei jedem zweiten (180 s im Cache; eine bis zu 60 s späte Antwort läuft trotzdem rechtzeitig ab), die Day-Ahead-Fahrpläne wie seit v5.9.1 stündlich. Ein Lauf ohne Fahrpläne: 22 Abrufe, 12–16 s.
- Neue Grenzflüsse stehen damit im Schnitt etwa eine Minute früher auf der Seite. ENTSO-E selbst veröffentlicht sie 23–34 Minuten nach der Viertelstunde (gemessen 01.12.2026).
- Kosten: rund 30.300 statt 22.300 ENTSO-E-Abrufe am Tag, solange die Seite wach ist (mit netztransparenz rund 36.000 ausgehende Abrufe). Spitze rund 80 Abrufe pro Minute bei 400 erlaubten (der Desk bremst bei 300). Speicher aller Jobs 72 MB von 512 MB; ein Grenzfluss-Lauf 0,15 s CPU (lokal gemessen).

Tests: 2 neue in `tests/test_fixed_docs.py` (Fahrpläne jeder zweite Lauf, Fehler werden nicht wiederverwendet).

## v5.9.1: Schneller auf der Seite, mit weniger Abrufen

Gemessen am 01.12.2026, 18:15–18:44, an der Live-Seite (5.9.0) gegen die Quellen selbst:

| Daten | Quelle veröffentlicht nach Ende der Viertelstunde | Desk danach |
|---|---:|---:|
| NRV-Saldo (netztransparenz) | 7–8 min | 10–32 s |
| Wind Onshore (ENTSO-E) | 24–31 min | 37–50 s |
| Last (ENTSO-E) | 39–46 min | 58–91 s |
| Grenzfluss AT (ENTSO-E) | 24–31 min | 49–51 s |

Dazu kamen bis zu 30 s, bis der Browser nachfragte. Der Großteil des Verzugs liegt bei den Quellen; beim Desk war noch etwas zu holen:

- **Feste Dokumente aus dem Cache.** Day-Ahead-Prognosen (A69 A01, A65 A01), der 08:00-Stand (A40) und die Day-Ahead-Fahrpläne (A09 A01) ändern sich nicht mehr, sobald sie den ganzen Tag abdecken. Dann bleiben sie 1 h im Cache (eine seltene späte Korrektur kommt also binnen einer Stunde an) statt alle 2 oder 5 Minuten neu geholt zu werden. Je Lauf: EE 2 statt 4, Last 1 statt 2, Grenzflüsse 45 statt 66 Abrufe. Geprüft: dieselben Reihen mit und ohne Cache.
- **Parallel statt nacheinander.** EE holte vier Dokumente nacheinander; an langsamen Tagen dauerte ein Lauf bis 266 s (gemessen), länger als sein Takt. Jetzt laufen die Abrufe gleichzeitig (ein Lauf 18 s), bei der Last ebenso.
- **Kürzere Takte, weniger Abrufe.** EE und Last jede Minute (statt alle 2), Grenzflüsse alle 4 (statt 5), Kraftwerke alle 10 Minuten (statt 15). ENTSO-E-Abrufe pro Tag, solange die Seite wach ist: rund 22.300 statt 24.100.
- **Browser.** Prüft alle 15 statt 30 s (nur ein paar Bytes; Panels werden nur geladen, wenn sie neu sind). Die nächste Prüfung ist eine Uhrzeit, keine Zahl von Takten: Browser lassen Timer in Hintergrund-Tabs nur einmal pro Minute laufen, die 30 s wurden dort zu etwa 6 Minuten. Zurück im Tab, Handy entsperrt oder wieder online: sofort prüfen. Ein über Mitternacht offener Desk springt auf den neuen Tag, statt den Vortag eingefroren zu zeigen; ein bewusst gewählter Tag bleibt.

Tests: 8 neue in `tests/test_fixed_docs.py` (vollständig/unvollständig, eine kurze Reihe hält das Dokument offen, keine Daten nicht cachen, welche Dokumente gecacht werden, EE-Abrufe gleichzeitig).

## Neu in v5.9: Day-Ahead-Preis neben dem reBAP

- **Day-Ahead im reBAP-Diagramm.** Preis der gekoppelten Day-Ahead-Auktion (SDAC) für DE-LU je Viertelstunde, gestrichelt wie jede Day-Ahead-Linie im Desk. Quelle ENTSO-E A44. Für DE-LU liefert ENTSO-E zwei Reihen: Sequenz 1 ist SDAC (15.10.2026: in 96 von 96 Viertelstunden gleich dem Spotpreis auf netztransparenz.de), Sequenz 2 eine andere Auktion (2 von 96 gleich). Vor dem 01.10.2025 stündlich; ein Stundenpreis gilt dann für seine vier Viertelstunden.
- **Kennzahl „Day-Ahead“** mit „reBAP − DA“ für dieselbe Viertelstunde wie der reBAP daneben.
- **Kein Mehraufwand im Minutentakt.** Der Preis steht seit etwa 13 Uhr am Vortag fest. Die langsame Spur holt ihn (ein Abruf), danach liegt er 6 Stunden im Cache; die Systembilanz liest nur den Cache, damit ein langsames ENTSO-E (30 s am 01.12.2026) sie nie aufhält. Nach einem Neustart erscheint die Linie spätestens mit der nächsten Minute. Fehlt der Preis oder scheitert der Abruf, bleibt das Panel wie bisher.
- **Preisachse gegen Ausreißer.** Ein reBAP von 6.742 €/MWh (09.10.2026) oder −6.643 €/MWh (06.04.2026) drückte den Rest des Tages zu einem Strich zusammen. Jetzt deckt die Achse den Großteil der Werte ab: die 10–90-%-Spanne von reBAP und Day-Ahead, je Seite um das 1,5-Fache dieser Spanne erweitert (mindestens 50 €/MWh). Nur was darüber hinausgeht, wird abgeschnitten: Die Linie verlässt das Diagramm, ein ▲/▼ markiert die Viertelstunde am Rand, der Kopf nennt den Extremwert mit Uhrzeit und Anzahl, die Hover-Box zeigt den echten Wert. An normalen Tagen greift das nicht (01.12.2026: Achse wie bisher). Ausgeblendete Linien zählen nicht mit.
- Negative Zahlen stehen jetzt überall mit echtem Minuszeichen (vorher „-38“ neben „−375“).

Tests: 10 neue in `tests/test_day_ahead.py` (Sequenzwahl am echten Dokument, komprimierte und stündliche Kurven, Cache, Fehler, Systembilanz ohne ENTSO-E-Abruf, Nachziehen der Preise).

## Neu in v5.9: eine späte Regelzone friert die Seite nicht mehr ein

**Anlass.** ENTSO-E veröffentlicht die Deutschland-Summe für Erzeugung (A75) und Last (A65) erst, wenn alle vier Regelzonen geliefert haben. Am 26.10.2026 fehlte Amprions Solar-Ist von Mitternacht bis mindestens zum frühen Nachmittag, am 10.11.2026 lieferte Amprion ab 09:45 nichts mehr: Solar, Wind Onshore, Last und Residuallast standen über fünf Stunden still, während 50Hertz, TenneT und TransnetBW unter einer Stunde alt waren. Die Statusleiste meldete dabei „Alle Quellen vollständig“.

- **Warnung statt grünem Haken.** `quality` sagt nur, ob Reihen vorhanden sind. Neu ist `freshness.stale`: Sind die offiziellen Ist-Werte am laufenden Tag älter als 90 Minuten (`STALE_ACTUAL_MINUTES`), wird die Statusleiste gelb und nennt die Regelzone, die fehlt, samt Uhrzeit. Bei den Grenzflüssen stehen die Grenzen ohne aktuelle Werte in der Kachel.
- **Überbrückung (`app/gapfill.py`).** Die Deutschland-Summe ist exakt die Summe der vier Regelzonen (20.10.–09.11.2026, 2020 Viertelstunden, A75 Solar/Onshore/Offshore und A65, Ist und Day-Ahead: maximale Abweichung 0,0 MW). Ist die offizielle Summe älter als 75 Minuten (`GAPFILL_AFTER_MINUTES`), fragt das Desk die Regelzonen einzeln ab. Haben alle geliefert, ist deren Summe der Wert. Fehlt genau eine, wird sie geschätzt; fehlen zwei, bleibt die Lücke.
- **Schätzung der fehlenden Regelzone.** Wind und Last: ihre eigene Day-Ahead-Prognose plus ihr letzter bekannter Fehler, der mit e^(−h/8 h) abklingt. Bei Wind und Solar übernimmt im selben Maß der Day-Ahead-Fehler der übrigen Regelzonen, skaliert auf die Größe der fehlenden; bei der Last nicht, dort überträgt sich der Fehler der Nachbarn nicht (geprüft, schlechter als ohne). Solar mit netztransparenz-Zugang: deren 15-Minuten-„Hochrechnung“ der Regelzone mal das Verhältnis ENTSO-E/Hochrechnung der 24 Stunden vor der Lücke. Schweigt die Hochrechnung zusammen mit der Regelzone (Amprion-Solar in der Nacht zum 01.12.2026: ENTSO-E und netztransparenz beide ab 30.11. 23:15 ohne Werte), gilt für die ganze Lücke das Verfahren ohne netztransparenz; nachts ist das 0 MW.
- **Was die netztransparenz-Hochrechnung ist – und was nicht.** Sie enthält nur die von den Netzbetreibern selbst vermarkteten EEG-Mengen, nicht die Gesamterzeugung: bei Solar je nach Regelzone 26–68 % (Verhältnis ENTSO-E/Hochrechnung im Median 1,5–3,9; bei Amprion an 21 Tagen zwischen 1,48 und 1,68; r > 0,996 je Viertelstunde), bei Wind rund 1 %. Als Ersatz für die Summe taugt sie nicht, als Echtzeit-Form für die Solarerzeugung einer Regelzone schon. Für Wind ist sie unbrauchbar (RMSE 0,8–1,0 GW, schlechter als die Prognose).
- **Kennzeichnung.** Offizielle Reihen bleiben unverändert (`… Actual`); die überbrückten Viertelstunden stehen getrennt in `… Actual Fill`. In der Oberfläche: gepunktete Fortsetzung der Ist-Linie, hellere Balken auf grauem Band, „≈“ und „Amprion geschätzt“ in der Kachel, ein Hinweis unter dem Diagramm. Kennzahlen `kpi.estimated`, `kpi.official_as_of`, `freshness.filled_through` und der Block `gapfill` (wer fehlt seit wann, Verfahren je Technologie). Der offizielle Wert ersetzt den vorläufigen, sobald er da ist.
- **Sicherungen.** Vor jeder Überbrückung müssen die Regelzonen an der jüngsten gemeinsamen Viertelstunde die offizielle Summe treffen (±0,2 %); sonst fehlt eine Regelzone schon länger als das Abfragefenster und es wird nichts gebildet. Eine fehlgeschlagene Abfrage zählt nie als „nicht geliefert“. Scheitert die Überbrückung an ENTSO-E, gilt die letzte gelungene bis zu 30 Minuten weiter. Nach 24 Stunden Funkstille wird nicht mehr geschätzt. Vergangene Tage werden nie überbrückt.
- **Kosten.** Nur solange die Summe hängt: 4 Abfragen (Regelzonen) plus 1 je fehlender Regelzone (ihre Prognose) je Panel und Aktualisierung, mit Zugang 1 Abfrage bei netztransparenz. `GAPFILL=0` schaltet die Überbrückung ab; die Warnung bleibt.

**Rückrechnung** (`scripts/gapfill_backtest.py`, 20.10.–09.11.2026): Für jede Regelzone, jede Technologie und 455 Lückenbeginne (stündlich) werden die Werte der Regelzone ausgeblendet und die Summe mit demselben Code wie im Betrieb neu gebildet. RMSE der Deutschland-Summe in MW nach Stunden Funkstille. „nur DA“: derselbe Fehler, wenn man für die fehlende Regelzone einfach ihre Day-Ahead-Prognose nimmt (die naheliegende Alternative; hängt nicht von der Lückenlänge ab). „Signal“ ist die Streuung des echten Day-Ahead-Fehlers, also der Größe, die die Kachel zeigt.

| Ausgeblendet | Größe | Verfahren | 1 h | 2 h | 4 h | 6 h | 12 h | 24 h | nur DA | Signal |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Amprion | Solar (Tagstunden) | netztransparenz × Verhältnis | 202 | 211 | 221 | 226 | 226 | 220 | 679 | 1856 |
| Amprion | Solar (Tagstunden) | ohne netztransparenz | 346 | 544 | 675 | 664 | 674 | 685 | 679 | 1856 |
| Amprion | Wind Onshore | Prognose + Fehler | 221 | 335 | 448 | 493 | 534 | 538 | 625 | 1684 |
| Amprion | Last | Prognose + Fehler | 830 | 877 | 992 | 1041 | 1126 | 1184 | 1211 | 1778 |
| Amprion | **Wind + Solar** | zusammen | 253 | 353 | 455 | 499 | 540 | 542 | 736 | 2229 |
| Amprion | **Residuallast** | zusammen | 895 | 986 | 1140 | 1212 | 1306 | 1355 | 1386 | 2688 |
| 50Hertz | Wind + Solar | zusammen | 322 | 451 | 566 | 604 | 607 | 607 | 745 | 2229 |
| TenneT | Wind + Solar | zusammen | 521 | 743 | 954 | 1037 | 1045 | 1062 | 1387 | 2229 |
| TransnetBW | Wind + Solar | zusammen | 130 | 153 | 172 | 176 | 174 | 167 | 306 | 2229 |
| 50Hertz | Residuallast | zusammen | 477 | 703 | 940 | 1075 | 1214 | 1276 | 1288 | 2688 |
| TenneT | Residuallast | zusammen | 682 | 987 | 1294 | 1458 | 1639 | 1671 | 2120 | 2688 |
| TransnetBW | Residuallast | zusammen | 205 | 291 | 377 | 409 | 435 | 450 | 607 | 2688 |

Lesart und Grenzen:

- Fehlt Amprion, liegt der Fehler der Wind-und-Solar-Summe bei 11 % (1 h) bis 24 % (24 h) des Signals. Eine Abweichung von 300 MW ist nach vier Stunden Lücke nicht mehr von null zu unterscheiden; eine von 2 GW schon.
- Die Residuallast ist deutlich gröber (33–50 % des Signals), weil die Last einer Regelzone sich aus den anderen nicht ableiten lässt. Sie ist ein Anhaltspunkt, kein Messwert.
- **Gegen „nur DA“:** In der ersten Stunde ist die Schätzung 1,5- bis 3-mal genauer (bei der Last am wenigsten), Solar mit netztransparenz den ganzen Tag rund dreimal. Danach schrumpft der Vorsprung: Amprion-Solar ohne netztransparenz ist nach etwa vier Stunden gleichauf mit der Prognose, bei Amprion und 50Hertz auch Last und Residuallast nach 24 Stunden; bei TenneT und TransnetBW bleibt die Residuallast gut 20 % besser. Einzelne Größen liegen nach 24 Stunden leicht darüber (50Hertz: Solar ohne netztransparenz 776 statt 721 MW, Wind 620 statt 582 MW; nicht in der Tabelle); die Summen Wind + Solar bleiben überall darunter.
- Fehlt TenneT (43 % des Onshore-Winds, der größte Teil des Offshore-Winds), bleibt der Fehler am größten, rund 1 GW nach vier Stunden, aber unter TenneTs eigener Prognose. Offshore hat nur zwei Regelzonen; dort gibt es keinen Quervergleich.
- **Erster echter Fall, 01.12.2026:** Amprion-Solar fehlte auf ENTSO-E und netztransparenz von 30.11. 23:15 bis zum Nachmittag, also galt das Verfahren ohne netztransparenz. Gegen die später gelieferten Werte: Fehler der Deutschland-Solarsumme 163 MW (33 Tagesviertelstunden 08:00–16:00), höchstens 377 MW; Amprions Prognose allein hätte 118 MW gehabt. Die Kachel hätte um 12:00 +1,19 GW über Day-Ahead gezeigt, echt waren +1,03 GW.
- Die Stichprobe sind drei Herbstwochen. Regeln Direktvermarkter Solar bei negativen Preisen ab, während die fest vergüteten Anlagen weiterlaufen, verschiebt sich das Verhältnis zur netztransparenz-Hochrechnung. Das kommt vor allem im Sommer vor und ist hier nicht geprüft.
- Die Tabelle ist in-sample: An dieser Stichprobe gewählt wurden die Abklingzeit (8 h aus 2/4/8 h) und das Verfahren je Größe (Quervergleich bei Wind und Solar ja, bei Last nein; netztransparenz bei Solar ja, bei Wind nein). Auf neuen Daten ist mit etwas größeren Fehlern zu rechnen.

Tests: 29 neue in `tests/test_v59.py` (Schätzer, Sicherungen, beide Panels gegen ein nachgebautes ENTSO-E, Rückfall bei Fehlern).

## v5.8.11: „keine Meldungen“ statt „keine Daten“

Antwortet ENTSO-E für eine Meldungsart mit „No matching data“, gibt es im Zeitraum schlicht keine solchen Meldungen (Belgien am 01.12.: keine Anlagenmeldungen, nur Blockmeldungen). Das zählte schon immer als vollständig, stand aber als gelber Chip „keine Daten“ da. Jetzt: ✓ „keine Meldungen“, kein Chip.

## v5.8.10: Kraftwerke gegen ENTSO-E nachgerechnet

Geprüft am 01.12.2026 mit einem eigenen Skript direkt gegen die ENTSO-E-API (eigene Abfrage, eigenes XML-Parsing), für den 30.11. und den 01.12.:

- **EE, Last, Residuallast, alle 11 Grenzen** (physisch, DA-Fahrplan, Gesamtfahrplan und die drei Summen) und **nicht verfügbare Leistung** in DE-LU, FR, NL und BE: in jeder Viertelstunde gleich, 0 Abweichungen. Der 25-Stunden-Tag 25.10. ebenso.
- **Meldungstabelle:** jede Zeile 1:1 in der neuesten Revision der Rohmeldung gefunden (Einheit, Nennleistung, verfügbare Leistung, Zeitraum, Revision).

Ein Fehler kam dabei heraus: Meldet ein Betreiber mehr verfügbare Leistung als die Nennleistung (COO 1 T am 30.11.: 173 MW verfügbar bei 158 MW nominal, vermutlich eine veraltete Nennleistung), galt das als „Leistung unbekannt“. Belgien stand deshalb den ganzen Tag auf „⚠ unvollständig“, die Kopfzeile meldete „Kraftwerke unvollständig“, und Summe und Δ15/30/60 min fehlten. Die Werte selbst waren richtig. Jetzt zählt verfügbar ≥ nominal als 0 MW nicht verfügbar; „unbekannt“ bleibt nur, wo die Nennleistung fehlt.

## v5.8.9: Vergangene Tage sagen nicht „jetzt“

- Ist ein anderer Tag als heute gewählt, heißen die Kacheln „zuletzt“ statt „jetzt“, „ganzer Tag“ statt „seit 00:00“ und „reBAP am Tag“ statt „reBAP heute“.
- **Tageswechsel:** Ein Tag, der gewählt wird, während noch ein Tag lädt, wird danach geladen (vorher wurde er still verworfen); Antworten für einen inzwischen abgewählten Tag werden ignoriert, und jedes Diagramm zeichnet auf dem Tag seiner Daten.
- **ENTSO-E-Rückfallebene:** Werte von ENTSO-E heißen vor der Abrechnung „vorläufig“, nicht mehr „offiziell“.

## v5.8.8: Systembilanz und reBAP direkt von den Netzbetreibern

Geprüft am 01.12.2026: ENTSO-E veröffentlicht für Deutschland dieselben Zahlen wie netztransparenz.de, nur später. A86 × 4 entspricht dem NRV-Saldo mit umgekehrtem Vorzeichen (30.11.: alle 96 Viertelstunden, im Mittel 1 MW Abweichung), A85 dem AEP-Schätzer (höchstens 0,005 €/MWh). Den abgerechneten reBAP hat netztransparenz Wochen früher: Für den 10.11. stand bei ENTSO-E am 01.12. noch die Schätzung, im Mittel 15,5 €/MWh und bis zu 224 €/MWh neben dem abgerechneten Preis. Der Satz „vorläufig, bis der offizielle ENTSO-E-Wert vorliegt“ war damit falsch.

- **Quelle:** Systembilanz (= −NRV-Saldo), reBAP und aFRR/mFRR kommen nur noch von netztransparenz.de, jede Minute mit 4 kleinen Abfragen; die 34 ENTSO-E-Abfragen pro Lauf entfallen. ENTSO-E (A86, A85, A24) bleibt Rückfallebene ohne netztransparenz-Zugang oder wenn dort der NRV-Saldo fehlt, dann höchstens alle 3 Minuten.
- **Betrieblich → abgerechnet:** Für Tage ab zwei Tagen Alter lädt das Dashboard zusätzlich die qualitätsgesicherten Werte (NRV-Saldo, aFRR/mFRR, abgerechneter reBAP) und ersetzt damit die betrieblichen je Viertelstunde. Kacheln und Diagrammköpfe sagen „betrieblich“, „Schätzung“ oder „abgerechnet“.
- **Ganzer Liefertag:** Alle Diagramme zeigen 00:00–24:00. Kurz nach Mitternacht werden zwei Viertelstunden nicht mehr über die ganze Breite gezogen, und übereinanderliegende Panels haben dieselbe Zeitachse.
- **y-Achse:** keine festen ganzen Zahlen mehr; ein schmaler Bereich (reBAP 188–190 €/MWh) zeigt 188,5 statt zweimal 189.
- **Texte:** Last-Panel „Netzlast“ statt „Stromverbrauch“; Kraftwerke „Nichtverfügbarkeitsmeldungen an ENTSO-E, für DE-LU, Frankreich, Niederlande und Belgien“ statt „Marktmeldungen (REMIT), Deutschland und Nachbarn“.
- **netztransparenz:** einmaliger Neuversuch bei Serverfehlern (5xx); fällt der betriebliche Abruf aus, reichen die qualitätsgesicherten Werte allein.

## v5.8.7: Drei Aktualisierungs-Spuren statt einer Schlange

Gemessen am 30.11.2026 abends: Ein kompletter Durchlauf aller Panels dauerte 4–6 Minuten, fast nur Warten auf ENTSO-E (Systembilanz 70–100 s, Grenzflüsse 86–108 s, EE bis 108 s), aber unter 1 s Rechenzeit. Weil alles nacheinander lief, kam die Systembilanz statt alle 3 nur alle 5,4 Minuten, und die fünf kleinen netztransparenz-Abfragen (NRV-Saldo, aFRR/mFRR, AEP-Schätzer) warteten jedes Mal auf 34 ENTSO-E-Abfragen.

- **Drei Spuren, je ein Thread:** netztransparenz allein (jede Minute), EE und Last (jede Minute seit v5.9.1, 3 ENTSO-E-Abfragen parallel), die großen ENTSO-E-Abrufe (Systembilanz-Dokumente alle 3 Minuten, Grenzflüsse alle 2 seit v5.9.2, Kraftwerke alle 10 seit v5.9.1). Eine langsame ENTSO-E-Antwort hält keine andere Spur mehr auf.
- **Systembilanz in zwei Teilen:** Der ENTSO-E-Teil und der netztransparenz-Teil werden getrennt abgerufen und gespeichert; das Panel entsteht aus dem jeweils neuesten Stand beider. Der Minuten-Abruf baut es nur neu, wenn netztransparenz neue Werte hat. Kein Teil kann den anderen auf einen älteren Stand zurücksetzen.
- **Ergebnis (lokal, 30.11. 22:56–23:06):** netztransparenz alle 63 s, EE und Last alle ~2 min, Systembilanz-Dokumente alle 3–3,5 min; neue NRV-Werte standen spätestens gut eine Minute nach ihrer Veröffentlichung im Panel. Rechenzeit ~4 s in knapp 10 min (inkl. Start), Speicher ~125 MB.
- **Last:** ENTSO-E rund 30 Abfragen pro Minute (Limit im Desk 300, ENTSO-E sperrt ab 400), netztransparenz 5 pro Minute (erlaubt sind 2 pro Sekunde und IP).
- **Variablen:** `REFRESH_BALANCING_NTP_SECONDS` (60, neu), `REFRESH_RENEWABLES_SECONDS` / `REFRESH_LOAD_SECONDS` (120, vorher 300), `REFRESH_BALANCING_SECONDS` (180), `REFRESH_BORDERS_SECONDS` (300), `REFRESH_OUTAGES_SECONDS` (900). `/health` zeigt die Spuren unter `refresh_lanes`.

## v5.8.6: Kraftwerksverfügbarkeit nutzt die ganze Breite

- Die Zeitachse ist fest auf den Tag gesetzt. Vorher verlängerte Plotly sie, bis die Zonen-Schilder ins Diagramm passten; auf dem Handy reichte sie bis in den nächsten Vormittag und der Tag belegte nur zwei Drittel der Breite. Die Schilder stehen jetzt im rechten Rand.

## v5.8.5: Eigene Hover-Box

- **Box:** Die Hover-Box zeichnet das Dashboard jetzt selbst statt Plotly. Jede Zeile hat dasselbe Linien- oder Balkensymbol wie die Legende, mit Farbe und Strichart (Ist durchgezogen, Day-Ahead gestrichelt); die Werte stehen rechtsbündig. Vorher waren die Symbole dünne Schriftzeichen, auf manchen Systemen kaum farbig.
- **Gekoppelter Hover:** Beim Wechsel in die nächste Viertelstunde verschwand die Box im Partner-Diagramm kurz und kam erst bei der nächsten Mausbewegung zurück. Plotly meldete beim Wechsel ein „Unhover“; das gibt es jetzt nicht mehr.

## v5.8.4: Viertelstunde als Zeitraum, gekoppelter Hover, Werte am Handy

- **Zeitraum statt Zeitpunkt:** Der Tooltip nennt die Lieferviertelstunde, z. B. „30.11., 13:00–13:15 MEZ“, wie ENTSO-E und EPEX.
- **Markierung:** Die Viertelstunde unter der Maus ist als schmales Band hinterlegt, statt mit einer gestrichelten Linie markiert.
- **Gekoppelt:** Diagramme eines Panels zeigen dieselbe Viertelstunde: Residuallast und Abweichung, Last und Abweichung, Systembilanz, reBAP und Regelenergie. Hat ein Diagramm dort keinen Wert, bleibt es leer.
- **Handy (Touchscreen):** Keine schwebende Box mehr. Tippen oder seitlich wischen zeigt Zeitraum und Werte im Kopf des Diagramms an den Legendeneinträgen; senkrecht wischen scrollt die Seite. Die Plätze für die Werte sind immer reserviert, das Diagramm verrutscht nicht. Tippen außerhalb blendet die Werte aus. Zoomen per Ziehen gibt es am Handy dafür nicht mehr.

## v5.8.3: Hover-Linie am Anfang der Viertelstunde

- **Hover:** Linie und Box stehen wieder am Anfang der Viertelstunde, nicht in ihrer Mitte. Der Tooltip zeigt weiter die Viertelstunde unter der Maus, auf der ganzen Stufe.
- **Keine Werte, kein Tooltip:** In Lücken und rechts vom letzten Wert erscheint kein Tooltip mehr; vorher sprang er auf den nächstgelegenen Wert, etwa den letzten Balken.

## v5.8.2: Jede Viertelstunde steht auf ihrem Platz

- **Balken:** Die Abweichungsbalken füllen ihre Viertelstunde (t bis t+15), bündig mit den Treppenlinien darüber. Vorher stellte Plotly „über“ und „unter Prognose“ nebeneinander: Der Balken „über Prognose“ für 14:00 stand auf 13:53–14:00, also im Feld von 13:45.
- **Tooltip:** Er zeigt immer die Viertelstunde unter der Maus, auch auf der rechten Hälfte einer Stufe; vorher sprang er dort schon auf die nächste. Die Hover-Linie stand dafür in der Mitte der Viertelstunde (in 5.8.3 wieder am Anfang).
- **Achse:** Die letzte Viertelstunde ist ganz zu sehen, nicht mehr nur zur Hälfte.
- **Kraftwerksverfügbarkeit:** Die Zonen-Schilder stehen hinter dem Ende der Linie, nicht mehr darauf.

## v5.8.1: Tooltips zeigen nur Werte der Viertelstunde

- **Fehler:** Der gemeinsame Tooltip der Liniendiagramme nahm für jede Linie den nächstgelegenen Punkt im Umkreis von 20 Pixeln. Endete das Ist um 14:00, stand sein 14:00-Wert auch bei 14:15, 14:30 und 14:45 im Tooltip, auf dem Handy noch länger. Dasselbe galt für Lücken mitten in einer Reihe. Die Daten selbst waren korrekt.
- **Jetzt:** Der Tooltip wird je Viertelstunde aus genau deren Werten gebaut; fehlt ein Wert, fehlt die Zeile. Betrifft alle Liniendiagramme.
- **Zeichnung:** Jede Treppenlinie zeichnet auch die Stufe ihrer letzten Viertelstunde und bricht bei fehlenden Viertelstunden ab, statt den letzten Wert weiterzuziehen.

## Neu in v5.8

- **Deutsch / Englisch.** Umschalter „EN“/„DE“ im Kopf: am Desktop rechts neben dem Design-Knopf, auf dem Handy in der Titelzeile (die Bedienzeile behält Platz für das Datum). Ohne gespeicherte Wahl entscheidet die Browsersprache (Deutsch → de, sonst en). Die Wahl wird im Browser gespeichert und vor dem ersten Zeichnen gesetzt – kein Aufblitzen der anderen Sprache.
- **Wie:** Statischer Text steht in beiden Sprachen in der Seite (`data-lang`, CSS zeigt eine), Attribute und Auswahllisten über `data-en-*`, erzeugter Text aus einem Wörterbuch (`TXT`, je Schlüssel Deutsch und Englisch). Zahlen, Datum und Uhrzeit folgen der Sprache (1.000,5 / 1,000.5; MESZ / CEST), auch in den Diagrammen.
- **Kleine Handys:** Datum bleibt bis 320 px Breite vollständig lesbar; ein Tipp aufs Datum öffnet den Kalender.

## Neu in v5.7.1

- **reBAP so aktuell wie netztransparenz.** ENTSO-E A85 ist 1:1 der AEP-Schätzer der Netzbetreiber (live geprüft 27./28.09.2026: 171 Viertelstunden, max. 0,005 €/MWh Rundung), kam am 28.09. abends aber über eine Stunde später. Viertelstunden nach dem letzten A85-Wert kommen jetzt direkt vom AEP-Schätzer auf netztransparenz.de (`NrvSaldo/AepSchaetzer/Betrieblich`). Kennzahlen `price_source` und `price_ntp_points` zeigen, woher der jüngste Wert stammt.
- **Methodik mit Zahlen:** Vorläufige Systembilanz gegen offiziellen A86-Wert, 26.–28.09.2026: 262 von 267 Viertelstunden ≤ 10 MW Abweichung (meist 0), fünf Ausreißer (Amprion) um 100–170 MW.

## Neu in v5.7

- **Ein Stil für alle Panels.** Jedes Diagramm hat einen eigenen Kopf mit Titel, Einheit und Farbschlüssel (echte Linienmuster als SVG). Die Schlüssel sind Schalter: ein Klick blendet die Reihe aus und wieder ein (z. B. FR im Kraftwerks-Diagramm). Keine Plotly-Legenden mehr, die auf dem Handy über den Daten liegen – die Köpfe umbrechen wie Text.
- **Beschreibungen in einem Satz, ohne Codes.** A75, A09/A05, A80/A77 & Co. stehen je Panel eingeklappt unter „Quellen & Methodik“. Status-Chips nur bei Problemen, vollständiger Status in der Methodik. Deutsche Bezeichnungen (Brennstoffe, Datenstatus, Day-Ahead statt DA in Diagrammen).
- **Teilgraphen als eigene Diagramme mit gemeinsamer Zeitachse.** Ziehen zoomt die Zeit (nur x), die Diagramme eines Panels zoomen gemeinsam, Doppelklick setzt zurück. Der Zoom bleibt bei Aktualisierungen erhalten.
- **Regelenergie wieder mit NRV-Saldo:** NRV-Saldo (gesamter Regelbedarf, gepunktet), aFRR und mFRR in einem Diagramm, alle mit dem deutschen Vorzeichen + = hochregeln. mFRR wird immer gezeigt, auch wenn sie null ist.

## Neu in v5.6

- **Systembilanz neu aufgeräumt.** Eine Größe, ein Vorzeichen, eine Einheit: Die Balken zeigen die Systembilanz in MW (A86-MWh × 4, + = lang). Die separate NRV-Linie entfällt – sie war dieselbe Größe mit umgekehrtem Vorzeichen. Stattdessen nehmen die Balken je Viertelstunde die frischeste Quelle: offiziell A86, sonst RZ-Saldo je Regelzone, sonst NRV-Saldo (live geprüft: NRV = Summe der RZ-Saldi, max. 3 MW Abweichung). Vorläufige Viertelstunden liegen in einem dezenten „vorläufig“-Band.
- **Keine Legende, keine Codes im Fließtext.** Jeder Teilgraph beschriftet sich selbst (Titel, Einheit, Farbschlüssel). Die Beschreibung ist ein Satz; Quellen, Verzüge und Sonderfälle stehen eingeklappt unter „Quellen & Methodik“. Status-Chips erscheinen nur noch bei Problemen.
- **Kacheln:** Systembilanz jetzt, reBAP jetzt, reBAP heute (Ø/Max/Min), Regelenergie jetzt (aFRR/mFRR). mFRR wird nur gezeichnet, wenn sie am Tag abgerufen wurde.

## Neu in v5.5

- **Kompakter Kopf:** „Aktualisieren“ ist jetzt ein ↻-Symbol (lädt die Seite neu; der Server holt die Daten ohnehin selbst im Hintergrund), „Auto“ heißt „Live“. Die Statuszeile zeigt nur „Stand hh:mm“ und ggf. die betroffenen Panels mit Klarnamen; Countdown und Details stehen im Tooltip. Auf dem Handy bleiben Datum, Heute, Live, ↻ und Design-Knopf in einer Zeile.
- **Kraftwerksverfügbarkeit in einem Diagramm:** DE-LU, FR, NL und BE als vier Linien in fester Farbreihenfolge (wie die Tabelle darüber), Namen direkt am Linienende, Tooltip mit allen Zonen in MW. Der Zonen-Umschalter entfällt.
- **Diagramme auf dem Handy:** Die Legende liegt über der Grafik statt auf den Daten, die Karte wächst um die Legendenhöhe. Zeitachse ohne gedrehte/abgeschnittene Beschriftung. Beim Drehen des Handys wird neu gezeichnet.

## Neu in v5.4.1

- Vorläufige Balken ohne Schraffur und ohne zusätzliche Balken-Spuren: blasse Füllung mit Rand in derselben Farbe, die regulären Balken behalten Breite und Position.
- Tooltips aller MW-Linien mit Einheit („37.242 MW“ statt „37.242“).
- Kraftwerks-Diagramm: „Nicht verfügbare Leistung DE-LU“ statt „DE-LU nicht verfügbar“ (las sich wie „keine Daten“).

## Neu in v5.4

- **Vorläufige Systembilanz aus netztransparenz.** Die A86-Summe wartet auf den langsamsten Netzbetreiber (meist TenneT, Median 33 min). Die Netzbetreiber veröffentlichen denselben Wert als RZ-Saldo bei netztransparenz früher (TenneT Median 16 min). Live geprüft: A86 = −RZ-Saldo ÷ 4, exakt für 50Hertz, TenneT, TransnetBW, r = −0,989 für Amprion; Stichprobe 25.09. 21:00: vorläufig 67,35 MWh, später A86 67,24 MWh. Die fehlenden Regelzonen der letzten Viertelstunden werden daraus ergänzt und als blasse Balken mit Rand („vorläufig“) gezeigt – gleiche Breite und Position wie die übrigen Balken; sobald A86 vollständig ist, ersetzt es die Werte. Der Stundenschnitt schließt sie ein (mit * markiert). Die A86-Kennzahl selbst bleibt reines ENTSO-E.
- **Abschalten ohne Code:** In Render unter Environment `NTP_IMBALANCE_NOWCAST=0` setzen – danach zeigen die Balken nur offizielle A86-Werte (ab v5.6 ohne NRV-Linie; die Kachel „Systembilanz jetzt“ nutzt den NRV-Saldo weiterhin).

## Neu in v5.3

- Hell/Dunkel-Umschalter oben rechts. Ohne Klick folgt die Seite dem Betriebssystem; eine Wahl wird im Browser gespeichert und vor dem ersten Zeichnen angewendet (kein Aufblitzen). Diagramme wechseln die Farben mit.

## Neu in v5.2.1

- Browser-Icon (SVG, PNG 32 px, Apple-Touch 180 px, `/favicon.ico`) und Copyright-Zeile im Footer.

## Neu in v5.2 gegenüber v5.1: Datenaktualität

Gemessen am 25.09.2026 gegen 18:25: Die Quellen erscheinen mit sehr unterschiedlichem Verzug nach Ende der Viertelstunde – netztransparenz NRV-Saldo/aFRR ~10 min, A86 je ÜNB 10–40 min (die Deutschland-Summe wartet auf den langsamsten, meist TenneT), reBAP ~25 min, EE-Ist und physische Flüsse ~40 min, Last-Ist ~55 min. v5.1 lud dazu bei jedem abgelaufenen Cache den ganzen Tag neu (114 Abfragen, 20–60 s Wartezeit für den ersten Besucher) und legte bis zu 10 min Cache auf den Verzug.

- **Hintergrund-Aktualisierung.** Ein Server-Thread hält den laufenden Tag warm: Systembilanz/reBAP/netztransparenz alle 3 min, EE, Last und Grenzen alle 5 min, Kraftwerke alle 15 min – strikt nacheinander, damit 0,1 CPU (Render Free) nicht blockiert. Besucher bekommen immer sofort den letzten Stand (Antwortzeit ~10–20 ms statt 20–60 s). Status unter `/health` (`refreshed`, `refresh_errors`).
- **Keine Verschlechterung durch Störungen.** Liefert ein Abruf ein schlechteres Ergebnis als vorher (z. B. „vollständig“ → „teilweise“ wegen eines ENTSO-E-Aussetzers), bleibt der vorherige Stand bis zu 30 min stehen – mit seinem echten Alter.
- **„System jetzt“ aus der frischesten Quelle.** A86 × 4 und −NRV-Saldo sind dieselbe Größe (live r = −0,993 bis −0,999). Die Kachel nimmt die jeweils neuere; das ist meist der NRV-Saldo, 15–30 min vor der A86-Summe. A86 steht als Bestätigung daneben.
- **Datenalter pro Kachel** („MTU 17:30 · 40 min alt“, läuft live mit). Oben steht jetzt „Server-Stand“ statt der Uhrzeit des Browser-Abrufs.
- **Browser lädt nur Geändertes.** Die Seite fragt alle 30 s `/api/freshness` (nur Cache, keine Upstream-Abfrage) und lädt ausschließlich Panels, die der Server neu gebaut hat.
- **Systembilanz-Panel parallel:** aFRR, mFRR, A85, A86 und netztransparenz gleichzeitig statt nacheinander (gemessen 65 s → 16 s beim Kaltstart).
- **gzip + Browser-Cache:** JSON-Panels ~10× kleiner, Plotly 4,8 MB → 1,5 MB und mit `?v=` einen Tag im Browser-Cache.
- **Betrieb auf Render Free:** Ein Uptime-Monitor sollte `/health` alle 5–10 min abrufen, sonst schläft der Dienst nach 15 min ein und der Hintergrund-Thread mit ihm. Ein Dienst rund um die Uhr braucht 720–744 der 750 Free-Stunden pro Workspace.

Neue optionale Variablen: `BACKGROUND_REFRESH` (Standard `1`), `REFRESH_BALANCING_SECONDS` (180), `REFRESH_RENEWABLES_SECONDS` / `REFRESH_LOAD_SECONDS` / `REFRESH_BORDERS_SECONDS` (300), `REFRESH_OUTAGES_SECONDS` (900), `STALE_MAX_SECONDS` (1800).

## Neu in v5.1 gegenüber v5.0

Fachliche Korrekturen nach Abgleich mit den ENTSO-E *Detailed Data Descriptions* v3r4, der netztransparenz.de-API-Dokumentation v1.14 und der reBAP-Modellbeschreibung:

- **Systembilanz (A86) streng nach TR 17.1.H.** Gezählt wird nur die Bilanz D (businessType A19). TR 17.1.H sieht einen zweiten Wert vor (MV − SV); eine weitere Zeitreihe im Dokument würde sonst still mitaddiert. `flowDirection` wird explizit gemappt: A01 = Überschuss (+, lang), A02 = Defizit (−, kurz), A03 = ausgeglichen (0). Unbekannte oder fehlende Codes werden verworfen und unter `sources.A86.ignored` gemeldet statt als positiv geraten. Werte in MW (MAW) werden in MWh umgerechnet.
- **Revisionen mit Richtungswechsel.** Bisher war die Richtung Teil des Revisionsschlüssels. Kippte eine Revision eine MTU von lang auf kurz, blieben beide Werte stehen und wurden verrechnet. Jetzt ersetzt die neueste Revision die MTU komplett.
- **reBAP als vorläufig gekennzeichnet.** Werte vom selben Tag sind operative Schätzungen; der Abrechnungspreis kommt später qualitätsgesichert. Die App liest `docStatus` (A01 vorläufig, A02 final, X01 geschätzt) und zeigt „vorläufig“, solange nicht final gemeldet ist.
- **Grenzflüsse richtig benannt.** „Ungeplant“ heißt jetzt „Phys. − Fahrplan“. Handelsfahrpläne enthalten laut TR 12.1.F keinen Redispatch/Countertrading, keine Regelenergie, keine Nothilfe. Pro Grenze dominieren Ring-/Transitflüsse (an Core-Grenzen ist der Fahrplan eine rechnerische Zerlegung der Nettopositionen). In der Summe heben sich Ringflüsse auf; der Rest ist laut Live-Check (unten) eine Mischung aus Countertrading, Regelenergie und Veröffentlichungs-Inkonsistenzen – Kontext, kein Handelssignal.
- **Ø 1 h neben der letzten MTU.** Die jüngsten Ist-Werte sind laut TR 16.1.B/C Hochrechnungen und werden mit Messwerten nachgezogen. EE-Abweichung, Residuallast-Überraschung und Systembilanz zeigen deshalb zusätzlich das Mittel der letzten vier MTUs.
- **Zeitumstellung.** Die Diagramme plotten intern in UTC und beschriften in Europe/Berlin. Vorher lagen am Tag der Rückstellung (z. B. 25.10.2026) die beiden Stunden 02:00–03:00 übereinander.
- **netztransparenz lokal:** Die Zugangsdaten wurden beim Import gelesen, bevor `.env` geladen war – lokal war netztransparenz deshalb immer „nicht konfiguriert“. Jetzt zur Laufzeit gelesen. Auf Render (echte Umgebungsvariablen) war das nicht betroffen.
- **Verbindungs-Pool** auf 64 erhöht (vorher 10 bei bis zu ~50 parallelen Abfragen → verworfene Verbindungen und neue TLS-Handshakes).
- **Nullwerte** werden in Balkendiagrammen keiner Seite mehr zugeordnet (vorher: 0 = „lang“ bzw. „über Prognose“).
- **Betrieb:** Logging aller abgefangenen Upstream-Fehler (Token maskiert, ohne Tracebacks), längerer Cache für vergangene Tage (`ENTSOE_PAST_DAY_CACHE_SECONDS`, Standard 1 h), Container läuft als unprivilegierter User, GitHub-Actions-Tests, Render deployt nur nach grünen Tests (`autoDeployTrigger: checksPass`).

### Live-Validierung (23. und 24.09.2026, echte ENTSO-E- und netztransparenz-Daten)

- `scripts/live_smoke.py`: 57 unabhängige XML-Vergleiche, 5.376 Punkte, alle ohne Abweichung.
- A86 wird von allen vier Regelzonen als businessType **A19**, Richtung **A01/A02**, Einheit **MWH**, docStatus **A01** (vorläufig) veröffentlicht.
- A86 (×4 → MW) gegen NRV-Saldo: **r = −0,993 / −0,999**, Maximum exakt bei Versatz 0, Residuum im Mittel 3–20 MW. Vorzeichen und Zeitachse stimmen.
- ENTSO-E-A85 am selben Tag = **AEP-Schätzer** von netztransparenz.de (96/96 Viertelstunden identisch).
- Grenzen, Summe „Phys. − Fahrplan“: Mittel +80 bzw. +570 MW, Standardabweichung 1,1–1,4 GW, Korrelation mit NRV-Saldo nur 0,13–0,21. Countertrading DE→DK1 bis 2,2 GW. HVDC-Grenzen (DK2, SE4) ≈ 0 wie erwartet.

## Neu in v5.0 gegenüber v4.4.1

- **Fester Vergleich gegen DA beim EE-Prognosefehler.** Bisher wechselte die Vergleichsbasis im Tagesverlauf von DA über ID zur laufenden Prognose (A18). A18 ist für vergangene Viertelstunden fast ein Nowcast. Am 22.09.2026 lag der mittlere Fehler gegen A18 bei 557 MW, gegen DA bei 1.213 MW. Jetzt gilt fest DA, der Vergleich gegen den ID-Stand wird separat gezeigt.
- **Grenzflüsse mit Gesamtfahrplan (A09, Vertragstyp A05).** Die Differenz „physisch − DA“ vermischte Intraday-Handel und Ringflüsse (Beispiel PL am 22.09.: DA +1.139 MW, physisch −18 MW). Jetzt werden DA, Intraday-XB und ungeplante Flüsse getrennt ausgewiesen, je Grenze und als Summe. Grenzen, auf denen den ganzen Tag 0 MW fließen (z. B. NordLink), werden markiert statt als „ok“ durchzugehen.
- **Kraftwerke: Lücke bei A77 geschlossen.** Bisher wurden Anlagenmeldungen (A77) verworfen, sobald eine Zone überhaupt Blockmeldungen (A80) hatte. Anlagen, die nur auf Anlagenebene melden (Windparks, viele GuD), fehlten dadurch. Jetzt werden A77-Meldungen ergänzt, wenn für dieselbe Anlage keine A80-Meldung vorliegt. Doppelzählung wird über die ID der Anlage ausgeschlossen.
- **Kraftwerke: Signal statt Bestand.** Der Fokus liegt auf DE-LU. Neu sind der Anteil ungeplanter Ausfälle, die Veränderung zu gestern je Zone und eine Liste neuer oder geänderter Meldungen der letzten 24 h (nach Veröffentlichungszeit). Die alte Summe über vier Länder mit 56 GW war fast nur Bestand: 70 % Ausfälle ab 30 Tagen, davon 23 GW französische Kernkraft in Revision.
- **Regelenergie.** Ist netztransparenz.de konfiguriert, werden NRV-Saldo und aFRR/mFRR für ganz Deutschland geholt, einschließlich Amprion. Ohne diese Zugangsdaten zeigt das Dashboard die ENTSO-E-Summe der drei veröffentlichenden Regelzonen und kennzeichnet sie ausdrücklich als „ohne AMPRION“. Sind die Preise für lang und kurz identisch, wird der reBAP als eine Linie dargestellt.
- **Absicherung.** `?day` ist auf den Zeitraum 2015 bis heute + 2 Tage begrenzt, denn jedes neue Datum kostet rund 115 Abfragen bei ENTSO-E. `/health` meldet, ob Basic Auth aktiv ist, und die Oberfläche warnt sichtbar, wenn die Seite öffentlich ist.
- **Neue Oberfläche:** eine Signalleiste, getrennte Diagramme statt Doppelachsen, Tabellen je Grenze und Zone, Hell- und Dunkelmodus sowie eine Handyansicht.
- **Entfernt:** Der Zeitpunkt „document created“ an den Prognosen war in Wahrheit der Abfragezeitpunkt und damit irreführend.

## Start lokal

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # ENTSOE_API_KEY eintragen
python -m uvicorn app.main:app --port 8000
```

**Ohne API-Key ansehen:** `python scripts/demo_server.py --port 8000` startet die echte App mit einer synthetischen ENTSO-E-Quelle. Parser, Aggregation und Oberfläche laufen vollständig durch, nur die Zahlen sind erfunden.

## Tests

```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v                                  # offline, 194 Tests
python scripts/live_smoke.py --env-file .env --day 2026-09-22            # echter ENTSO-E-Abgleich
python scripts/ntp_check.py --day 2026-09-22                             # netztransparenz.de-Zugang prüfen
python scripts/gapfill_backtest.py --start 2026-10-20 --end 2026-11-10 --cache /tmp/gapfill   # Rückrechnung der Überbrückung (v5.9)
python scripts/smoke_http.py --base-url https://de-power-desk.onrender.com --day 2026-09-22 --user … --password …
```

## Datenquellen und Grenzen

- **EE, Last:** DE Member State (10Y1001A1001A83F). A75/A16 Ist, A69 A01/A40/A18, A65 A16/A01. Residuallast = Last − Solar − Wind; Biomasse und Laufwasser zählen nicht dazu. Hängt die Summe an einer Regelzone, kommen dieselben Dokumente je Regelzone hinzu (50Hertz, Amprion, TenneT, TransnetBW), siehe v5.9.
- **Grenzen:** DE-LU gegenüber 11 Nachbarn. A11 physisch, A09 A01 (DA) und A09 A05 (Gesamt). Eine Summe wird nur gebildet, wenn alle Grenzen zur selben Viertelstunde Daten haben.
- **Kraftwerke:** A80 und A77 für DE-LU, FR, NL, BE; die neueste Revision zählt, Stornierungen werden entfernt, pro Einheit gilt die größte Einschränkung. Die Veränderung über 24 h vergleicht beide Zeitpunkte mit dem heutigen Wissensstand. „Neu oder geändert“ richtet sich nach dem `createdDateTime` der Meldung.
- **Regelenergie:** A86 = Bilanz D nach TR 17.1.H (DDD v3r4: D > 0 Überschuss, D < 0 Defizit), nur businessType A19; `flowDirection` A01 = Überschuss, A02 = Defizit, A03 = ausgeglichen. Das Vorzeichen wurde zusätzlich an Live-Daten vom 22.09.2026 geprüft (r = −0,65 mit dem Netto-aFRR-Abruf; negativ heißt kurz). reBAP am selben Tag ist vorläufig. Beim NRV-Saldo gilt die deutsche Konvention: positiv heißt Unterdeckung. Die Anbindung an netztransparenz.de folgt der offiziellen API-Dokumentation (v1.14) und erkennt die URL-Form selbst. `scripts/ntp_check.py` prüft den Zugang, siehe DEPLOY-RENDER.md.
- Fehlende Daten werden nie als 0 dargestellt. Historische ENTSO-E-Daten können revidiert werden.

Code: MIT. Daten: ENTSO-E Transparency Platform, netztransparenz.de; es gelten deren Nutzungsbedingungen. Keine Anlageberatung.
