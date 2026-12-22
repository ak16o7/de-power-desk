# Methodology

Adds to the "Sources & methodology" sections on the page.

## Day-ahead forecast

The day-ahead forecast for wind and solar (ENTSO-E A69, process A01) is the TSOs' forecast for the
next day, published by 18:00 the day before. The day-ahead auction closes at 12:00. For some
control areas a forecast state before the auction is documented: TenneT wind 8:00, 50Hertz wind
and solar 9:00 (per the TSOs). For the other forecasts the exact state is not verified. The load
forecast (A65) must be published no later than two hours before the day-ahead auction closes,
under Regulation (EU) 543/2013.

That makes the day-ahead forecast an established, freely available reference for the original
day-ahead expectation, but not a picture of the consensus the market actually traded.

Later states: A40 is the intraday forecast of the delivery day. From 1 to 20 Dec 2026 it came in
three steps every day: offshore at about 07:33, solar and onshore at 08:03, the last version at
09:48. A18 is the running forecast: offshore from the evening before, solar and onshore from about
10:20, then roughly every 15 minutes.

## Data sources and limits

- **Renewables, load:** DE member state (10Y1001A1001A83F). A75/A16 actuals, A69 A01/A40/A18,
  A65 A16/A01. Residual load = load − solar − wind; biomass and run-of-river are not subtracted. If
  the total is waiting on one control area, the same documents are fetched per control area
  (50Hertz, Amprion, TenneT, TransnetBW), see [changelog 5.9.0](../CHANGELOG.md).
- **Borders:** DE-LU against 11 neighbours. A11 physical, A09 A01 (DA) and A09 A05 (total). A sum
  is only formed when every border has data for the same quarter hour.
- **Power plants:** A80 and A77 for DE-LU, FR, NL, BE; the latest revision counts, cancellations
  are removed, per unit the largest restriction applies. The 24 h change compares both points in
  time with today's knowledge. "New or updated" goes by the notice's `createdDateTime`.
- **Balancing:** A86 = balance D per TR 17.1.H (DDD v3r4: D > 0 surplus, D < 0 deficit), only
  businessType A19; `flowDirection` A01 = surplus, A02 = deficit, A03 = balanced. The sign was
  also checked against live data from 22 Sep 2026 (r = −0.65 with net aFRR activation; negative
  means short). reBAP on the same day is preliminary. The NRV balance follows the German
  convention: positive means the system is short. The netztransparenz.de connection follows the
  official API documentation (v1.14) and detects the URL form by itself. `scripts/ntp_check.py`
  checks access, see DEPLOY-RENDER.md.
- Missing data is never shown as 0. Historical ENTSO-E data can be revised.

## Live system state

The box above the system balance chart loads the NRV balance per minute
(`NrvSaldo/nrvSaldoMinute/Betrieblich`) and the NRV traffic light (`TrafficLight`) from
netztransparenz.de. A minute value shows up in the API 104 to 150 seconds after the minute ends,
usually after 120 to 125 seconds, and on netztransparenz.de at the same time (measured
4 Dec 2026). From 110 seconds on the server polls every 5 seconds until the minute is there,
otherwise every 30 seconds; the page waits via long polling and shows the minute 1 to 3 seconds
after the API. Values between −500 and +500 MW are published by the TSOs only as "-"; in the chart
that is the grey band. Over the 60 days to 2 Dec 2026, 70 % of all minutes fell in that band, up
to 85 % at night.

The chart shows the hour up to now with the sign of the system balance (−NRV balance): up is long,
down is short. The vertical line sits at the end of the latest reported minute. Everything left of
it is reported, as a value or as "-"; a missing minute (N.A.) is hatched yellow. Right of it, up to
now, is hatched: not reported yet. The traffic light sits in the header, with the time it has
been in that state since.

The traffic light is the TSOs' own signal, recalculated every minute from the 5-minute moving
average of the NRV balance divided by the dimensioned balancing reserve (aFRR and mFRR): blue up
to ±500 MW, green up to 60 %, yellow up to 80 %, red above, each with a direction. In the week to
3 Dec 2026 it was blue 79 % of the time, green towards short 16 % and green towards long 5 %,
never yellow or red. If the latest traffic light minute is more than 10 minutes old, it counts as
stale.

On 3 Dec 2026 netztransparenz answered some traffic light requests with a time window shifted one
hour back. The live requests therefore ask up to one hour into the future.

The box describes the system state and is not a trading recommendation. Deliberate balancing
group deviations are not allowed in Germany.

### Direction model (not on the page)

A logistic regression per lead k (minutes from the end of the latest minute value to the start of
delivery, k = 7 to 22) estimates whether the next tradable quarter hour will be short. Inputs:
latest minute value, mean of the last 3 and 10 minutes (each /500 MW), number of minutes above
minus below 500 MW among the last 3, quarter hour within the hour, time of day (sin/cos, UTC).
Trained on 4 Oct – 2 Dec 2026, tested on the last third (1,913 quarter hours):

| Lead k | Direction right | Signal ≥ 75 % in | of which right |
|---:|---:|---:|---:|
| 7 (gate closure) | 63 % | 25 % | 80 % |
| 10 | 60 % | 14 % | 80 % |
| 12 | 60 % | 7 % | 78 % |
| 17 | 59 % | 3 % | 81 % |
| 22 | 59 % | 1 % | 67 % |

"Always short" scores 59 % over the test period. Across all quarter hours that is hardly better,
and in early December the system was short in 76 % of quarter hours. That is why the model is not
on the page. After a few weeks outside the training period it gets checked against two baselines:
the usual share of short quarter hours by time of day, and the direction of the last published
quarter hour. Refit: `scripts/nrv_direction_fit.py`; hit rate: `nrv_track` in `app/main.py`.

## Forecast revisions

The revision tile compares the newest forecast (per technology: A18, else A40, else day-ahead) for
the next four hours with day-ahead, and with its own state at the start of a quarter hour one hour
earlier (at 12:32: 11:30). ENTSO-E only hands out the newest version, so the desk remembers the last
hour in memory; after a restart the second figure is back within 75 minutes. Typical size for the
wind and solar total per quarter hour (8 to 18 Dec 2026, median / 90 % at most): 180 / 640 MW in one
hour, 1.8 / 3.8 GW against day-ahead.

## The day and the night

A panel covers one delivery day, 00:00 to 24:00. Today's panels are built from 18:00 the evening
before, because actuals come 10 to 40 minutes after the quarter hour. Until 06:00 the charts show
that evening. Figures for the day (mean, largest deviation, peak, reBAP mean) start at 00:00.
