# DE Power Desk

[![tests](https://img.shields.io/github/actions/workflow/status/ak16o7/de-power-desk/tests.yml?branch=main&label=tests)](https://github.com/ak16o7/de-power-desk/actions/workflows/tests.yml)
[![live](https://img.shields.io/badge/live-de--power--desk.onrender.com-2a78d6)](https://de-power-desk.onrender.com/)
[![license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Dashboard for the German intraday power market. For every quarter hour it shows how far wind,
solar and load deviate from the day-ahead forecast, plus cross-border flows, plant outages, the
system balance and reBAP. Data comes from ENTSO-E and netztransparenz.de. The interface switches
between German and English.

Live: https://de-power-desk.onrender.com

![Screenshot](docs/screenshot.png)

## Tiles

| Tile | Shows |
|---|---|
| RES actual vs. DA forecast | Wind and solar actual minus day-ahead forecast, split into solar, onshore and offshore |
| RES revision next 4 h | Newest forecast minus day-ahead for the next four hours, and its change since three earlier quarter hours (15, 30 and 60 minutes before the current one). The renewables panel shows both per quarter hour |
| Residual load vs. DA | (Load − wind − solar) actual minus day-ahead |
| Physical net import | Physical flow, DA schedule and total schedule across 11 borders |
| Power plant availability | Unavailable capacity in DE-LU, of which unplanned, change since yesterday. The panel adds FR, NL and BE |
| System balance / reBAP | NRV balance, reBAP and day-ahead price, aFRR and mFRR. Above it, live: the NRV balance per minute for the last hour and the TSOs' NRV traffic light |

Below the tiles, the panels show the whole delivery day. Missing values stay empty instead of 0;
preliminary and estimated values are marked. If a control area delivers its data late, the desk
estimates its share and shows a warning.

## Data sources

| Panel | Source | Refresh |
|---|---|---|
| System balance, reBAP, balancing energy | netztransparenz.de, without access ENTSO-E A86/A85/A24 | every minute |
| Live system state | netztransparenz.de, NRV balance per minute and NRV traffic light | as soon as published, checked every 5 seconds |
| Renewables | ENTSO-E A75, A69 | every minute |
| Load | ENTSO-E A65 | every minute |
| Cross-border flows | ENTSO-E A11, A09 | every 2 minutes |
| Power plants | ENTSO-E A80, A77 | every 10 minutes |
| Day-ahead price | ENTSO-E A44; for a day ENTSO-E does not have, Energy-Charts (same SDAC result, data Bundesnetzagentur \| SMARD.de, CC BY 4.0), marked in the panel | until the day is complete |

The open page shows new data about a second after the server has it. If ENTSO-E does not answer
a request, the last values stay, marked with their time, and only that request is repeated.

ENTSO-E publishes actuals about 20 to 50 minutes after the end of the quarter hour,
netztransparenz after 5 to 10 minutes. The day-ahead forecast is out by 18:00 the day before.
For TenneT (wind 8:00) and 50Hertz (wind and solar 9:00) a forecast state before the auction is
documented. Details in [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## Run locally

```bash
git clone https://github.com/ak16o7/de-power-desk.git && cd de-power-desk
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add your ENTSOE_API_KEY
uvicorn app.main:app --port 8000
```

Without an ENTSO-E key you can look at the interface with synthetic data:
`python scripts/demo_server.py --port 8000`. With Docker: `docker compose up --build`.

The API key is free: create an account on the
[ENTSO-E Transparency Platform](https://transparency.entsoe.eu/) and request API access.

## Configuration

| Variable | |
|---|---|
| `ENTSOE_API_KEY` | ENTSO-E token, required |
| `NTP_CLIENT_ID`, `NTP_CLIENT_SECRET` | Access to netztransparenz.de for system balance, reBAP and balancing energy |
| `DASHBOARD_USERNAME`, `DASHBOARD_PASSWORD` | Login via HTTP basic auth |
| `GAPFILL` | `0` turns off the estimate for late control areas |
| `REFRESH_*_SECONDS` | Refresh interval per panel |

All variables with their defaults are in [`.env.example`](.env.example).

## Deployment

The desk runs as a Docker service on Render. A push to `main` goes live once the tests pass. To
keep the free plan from falling asleep, an uptime monitor calls `/health` every few minutes. More
in [DEPLOY-RENDER.md](DEPLOY-RENDER.md).

## Tests

```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests
```

The tests run offline against stored ENTSO-E documents. For checks against the real sources there
are `scripts/live_smoke.py` (ENTSO-E), `scripts/ntp_check.py` (netztransparenz) and
`scripts/gapfill_backtest.py` (replays the estimate). `scripts/nrv_direction_fit.py` refits the
direction model for the NRV balance.

## Layout

```
app/
  main.py        FastAPI, fetching, panels, background refresh
  ntp.py         netztransparenz.de client
  gapfill.py     estimate for a late control area
  quality.py     completeness per panel
  nrv_direction.json  direction model for the NRV balance (not on the page, for evaluation)
  static/        app.js, style.css, Plotly
  templates/     index.html
scripts/         demo server, live checks, replay
tests/
docs/
```

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## Licence

MIT. The data comes from the ENTSO-E Transparency Platform and netztransparenz.de; their terms of
use apply. Not investment advice.
