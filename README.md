# DE Power Desk

[![tests](https://img.shields.io/github/actions/workflow/status/ak16o7/de-power-desk/tests.yml?branch=main&label=tests)](https://github.com/ak16o7/de-power-desk/actions/workflows/tests.yml)
[![live](https://img.shields.io/badge/live-de--power--desk.onrender.com-2a78d6)](https://de-power-desk.onrender.com/)
[![license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Intraday-Fundamentaldaten für den deutschen Strommarkt auf einer Seite: Erneuerbare gegen Prognose, Residuallast, Grenzflüsse, Kraftwerksausfälle, Systembilanz und reBAP. Je Viertelstunde, live aus ENTSO-E und netztransparenz.de.

**→ [de-power-desk.onrender.com](https://de-power-desk.onrender.com/)**

![DE Power Desk](docs/screenshot.png)

## Was der Desk zeigt

| Kachel | Inhalt | Wozu |
|---|---|---|
| **EE-Ist vs. DA** | Wind + Solar Ist minus Day-Ahead-Prognose, je Technologie | Überraschung gegenüber der Erwartung zur Auktion |
| **EE-Revision 4 h** | Laufende Prognose minus Day-Ahead für die nächsten 4 Stunden | Das vorausschauende Signal |
| **Residuallast vs. DA** | (Last − Wind − Solar) Ist minus Day-Ahead | Was Kraftwerke und Importe zusätzlich decken müssen |
| **Netto-Import** | Physischer Fluss, DA-Fahrplan und Gesamtfahrplan über 11 Grenzen | Grenzüberschreitender Intraday-Handel, Regelenergie-Austausch |
| **Kraftwerke** | Nicht verfügbare Leistung in DE-LU, davon ungeplant, Δ 24 h; im Panel auch FR, NL, BE | Neue Ausfälle sind das Signal, nicht der Bestand |
| **Systembilanz / reBAP** | NRV-Saldo, reBAP neben dem Day-Ahead-Preis, aFRR/mFRR | Ist das System kurz oder lang |

Darunter je Panel die Viertelstunden des ganzen Liefertags, mit Hover, Zoom und vergangenen Tagen.

- **Keine erfundenen Nullen.** Fehlende Daten bleiben leer. Vorläufige und geschätzte Werte sind gekennzeichnet und werden durch die offiziellen ersetzt.
- **Späte Regelzone.** Liefert ein Netzbetreiber nicht, warnt der Desk und schätzt die fehlende Regelzone. Über drei Wochen rückgerechnet und an einem echten Ausfall geprüft.
- **Nachgerechnet.** Alle Panels sind mit eigenen Skripten direkt gegen ENTSO-E und netztransparenz geprüft, je Viertelstunde.
- **Überall lesbar.** Desktop und Handy, hell und dunkel, Deutsch und Englisch.

## Quellen und Aktualität

| Panel | Quelle | Abruf | Quelle veröffentlicht* |
|---|---|---|---|
| Systembilanz, reBAP, Regelenergie | netztransparenz.de (ohne Zugang: ENTSO-E A86/A85/A24) | jede Minute | nach 5–10 min, reBAP-Schätzer nach ~20 min |
| Erneuerbare | ENTSO-E A75, A69 (Day-Ahead, 08:00, laufend) | jede Minute | nach 22–34 min |
| Last, Residuallast | ENTSO-E A65 | jede Minute | nach 36–49 min |
| Grenzflüsse | ENTSO-E A11, A09 | alle 2 min | nach 21–34 min |
| Kraftwerke | ENTSO-E A80, A77 | alle 10 min | je Meldung |
| Day-Ahead-Preis | ENTSO-E A44 (SDAC, DE-LU) | alle 15 min, bis vollständig | ab ~13:00 am Vortag |

\* nach Ende der Viertelstunde, gemessen am 01.12.2026. Der Desk legt rund eine Minute drauf, bei Grenzflüssen bis zu zwei. Die Seite prüft alle 15 Sekunden auf neue Daten.

Die Day-Ahead-Prognose der Netzbetreiber erscheint bis 18:00 am Vortag. Bei Wind ist es ein Stand von vor der Auktion (TenneT 08:00, 50Hertz 09:00), die beste frei verfügbare Näherung für die Erwartung zur Auktion. Mehr dazu in der [Methodik](docs/METHODIK.md).

## Schnellstart

```bash
git clone https://github.com/ak16o7/de-power-desk.git && cd de-power-desk
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # ENTSOE_API_KEY eintragen
uvicorn app.main:app --port 8000
```

Dann <http://localhost:8000> öffnen.

- **Ohne API-Key:** `python scripts/demo_server.py --port 8000` startet die echte App mit synthetischen Daten.
- **Docker:** `docker compose up --build`
- **API-Key:** kostenlos. Konto auf der [ENTSO-E Transparency Platform](https://transparency.entsoe.eu/) anlegen und den API-Zugang beantragen.

## Konfiguration

| Variable | | Wirkung |
|---|---|---|
| `ENTSOE_API_KEY` | Pflicht | ENTSO-E-Token |
| `NTP_CLIENT_ID`, `NTP_CLIENT_SECRET` | optional | netztransparenz.de: Systembilanz, reBAP und Regelenergie für ganz Deutschland, minütlich |
| `DASHBOARD_USERNAME`, `DASHBOARD_PASSWORD` | empfohlen | Login per HTTP Basic Auth. Bewusst öffentlich: `DASHBOARD_PUBLIC_OK=true` |
| `GAPFILL` | optional | `0` schaltet die Schätzung später Regelzonen ab, die Warnung bleibt |
| `REFRESH_*_SECONDS` | optional | Abruftakte je Panel |

Alle Variablen mit Standardwerten: [`.env.example`](.env.example).

## Betrieb

Läuft als Docker-Dienst auf Render und deployt automatisch, sobald die Tests auf `main` grün sind. Auf dem Free-Tarif hält ein Ping auf `/health` alle 5 Minuten den Dienst wach; Daten holt der Server unabhängig davon selbst. Details: [DEPLOY-RENDER.md](DEPLOY-RENDER.md).

## Tests

```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests     # 232 Tests, offline, mit echten ENTSO-E-Dokumenten als Fixtures
```

| Skript | Prüft |
|---|---|
| `scripts/live_smoke.py` | Alle Panels gegen die echte ENTSO-E-API, als nachvollziehbares Protokoll |
| `scripts/ntp_check.py` | Zugang zu netztransparenz.de und das Einlesen der Daten |
| `scripts/gapfill_backtest.py` | Rückrechnung der Schätzung einer späten Regelzone |
| `scripts/smoke_http.py` | Einen laufenden Dienst von außen, nur lesend |

## Aufbau

```
app/
  main.py        FastAPI, Abrufe, Panels, Hintergrund-Aktualisierung
  ntp.py         netztransparenz.de-Client
  gapfill.py     Schätzung einer verspäteten Regelzone
  quality.py     Vollständigkeit je Panel
  static/        app.js (Diagramme, Hover), style.css, Plotly lokal
  templates/     index.html
scripts/         Demo-Server, Live-Prüfungen, Rückrechnung
tests/           Unit-Tests
docs/            Methodik, Screenshot
```

Was sich wann geändert hat, mit Messungen und Prüfungen: [CHANGELOG.md](CHANGELOG.md).

## Lizenz

Code: [MIT](LICENSE). Daten: ENTSO-E Transparency Platform und netztransparenz.de, es gelten deren Nutzungsbedingungen. Keine Anlageberatung.
