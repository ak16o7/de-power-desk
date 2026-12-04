# DE Power Desk

[![tests](https://img.shields.io/github/actions/workflow/status/ak16o7/de-power-desk/tests.yml?branch=main&label=tests)](https://github.com/ak16o7/de-power-desk/actions/workflows/tests.yml)
[![live](https://img.shields.io/badge/live-de--power--desk.onrender.com-2a78d6)](https://de-power-desk.onrender.com/)
[![license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Dashboard für den deutschen Intraday-Strommarkt. Es zeigt je Viertelstunde, wie weit Wind, Solar und Last von der Day-Ahead-Prognose abweichen, dazu Grenzflüsse, Kraftwerksausfälle, Systembilanz und reBAP. Die Daten kommen von ENTSO-E und netztransparenz.de.

Live-Version: https://de-power-desk.onrender.com

![Screenshot](docs/screenshot.png)

## Kacheln

| Kachel | Inhalt |
|---|---|
| EE-Ist vs. DA | Wind und Solar Ist minus Day-Ahead-Prognose, aufgeteilt nach Solar, Onshore und Offshore |
| EE-Revision 4 h | Laufende Prognose minus Day-Ahead für die nächsten vier Stunden |
| Residuallast vs. DA | (Last − Wind − Solar) Ist minus Day-Ahead |
| Netto-Import | Physischer Fluss, DA-Fahrplan und Gesamtfahrplan über 11 Grenzen |
| Kraftwerke | Nicht verfügbare Leistung in DE-LU, davon ungeplant, Veränderung zu gestern. Im Panel zusätzlich FR, NL und BE |
| Systembilanz / reBAP | NRV-Saldo, reBAP und Day-Ahead-Preis, aFRR und mFRR. Darüber live der NRV-Saldo je Minute der letzten Stunde und die NRV-Saldo-Ampel |

Unter den Kacheln zeigen die Panels den Verlauf des ganzen Liefertags. Fehlende Werte bleiben leer statt 0, vorläufige und geschätzte Werte sind markiert. Liefert eine Regelzone ihre Daten zu spät, schätzt der Desk ihren Anteil und zeigt eine Warnung.

## Datenquellen

| Panel | Quelle | Abruf |
|---|---|---|
| Systembilanz, reBAP, Regelenergie | netztransparenz.de, ohne Zugang ENTSO-E A86/A85/A24 | jede Minute |
| Systemlage live | netztransparenz.de, NRV-Saldo je Minute und NRV-Saldo-Ampel | sobald veröffentlicht, Prüfung alle 5 Sekunden |
| Erneuerbare | ENTSO-E A75, A69 | jede Minute |
| Last | ENTSO-E A65 | jede Minute |
| Grenzflüsse | ENTSO-E A11, A09 | alle 2 Minuten |
| Kraftwerke | ENTSO-E A80, A77 | alle 10 Minuten |
| Day-Ahead-Preis | ENTSO-E A44 | bis der Tag vollständig ist |

ENTSO-E veröffentlicht Ist-Werte etwa 20 bis 50 Minuten nach Ende der Viertelstunde, netztransparenz nach 5 bis 10 Minuten. Die Day-Ahead-Prognose erscheint bis 18:00 am Vortag. Für TenneT (Wind 8:00) und 50Hertz (Wind und Solar 9:00) ist ein Prognosestand vor der Auktion dokumentiert. Details in [docs/METHODIK.md](docs/METHODIK.md).

## Lokal starten

```bash
git clone https://github.com/ak16o7/de-power-desk.git && cd de-power-desk
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # ENTSOE_API_KEY eintragen
uvicorn app.main:app --port 8000
```

Ohne ENTSO-E-Key lässt sich die Oberfläche mit synthetischen Daten ansehen: `python scripts/demo_server.py --port 8000`. Mit Docker geht es über `docker compose up --build`.

Den API-Key gibt es kostenlos: Konto auf der [ENTSO-E Transparency Platform](https://transparency.entsoe.eu/) anlegen und den API-Zugang beantragen.

## Konfiguration

| Variable | |
|---|---|
| `ENTSOE_API_KEY` | ENTSO-E-Token, Pflicht |
| `NTP_CLIENT_ID`, `NTP_CLIENT_SECRET` | Zugang zu netztransparenz.de für Systembilanz, reBAP und Regelenergie |
| `DASHBOARD_USERNAME`, `DASHBOARD_PASSWORD` | Login per HTTP Basic Auth |
| `GAPFILL` | `0` schaltet die Schätzung verspäteter Regelzonen ab |
| `REFRESH_*_SECONDS` | Abruftakte je Panel |

Alle Variablen mit Standardwerten stehen in [`.env.example`](.env.example).

## Deployment

Der Desk läuft als Docker-Dienst auf Render. Ein Push auf `main` geht live, sobald die Tests durch sind. Damit der Free-Tarif nicht einschläft, ruft ein Uptime-Monitor alle paar Minuten `/health` auf. Mehr in [DEPLOY-RENDER.md](DEPLOY-RENDER.md).

## Tests

```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests
```

Die Tests laufen offline gegen gespeicherte ENTSO-E-Dokumente. Für Abgleiche mit den echten Quellen gibt es `scripts/live_smoke.py` (ENTSO-E), `scripts/ntp_check.py` (netztransparenz) und `scripts/gapfill_backtest.py` (Rückrechnung der Schätzung). `scripts/nrv_direction_fit.py` passt das Richtungsmodell für den NRV-Saldo neu an.

## Aufbau

```
app/
  main.py        FastAPI, Abrufe, Panels, Hintergrund-Aktualisierung
  ntp.py         netztransparenz.de-Client
  gapfill.py     Schätzung einer verspäteten Regelzone
  quality.py     Vollständigkeit je Panel
  nrv_direction.json  Richtungsmodell für den NRV-Saldo (nicht auf der Seite, zur Auswertung)
  static/        app.js, style.css, Plotly
  templates/     index.html
scripts/         Demo-Server, Live-Abgleiche, Rückrechnung
tests/
docs/
```

## Changelog

Siehe [CHANGELOG.md](CHANGELOG.md).

## Lizenz

MIT. Die Daten stammen von der ENTSO-E Transparency Platform und netztransparenz.de, es gelten deren Nutzungsbedingungen. Keine Anlageberatung.
