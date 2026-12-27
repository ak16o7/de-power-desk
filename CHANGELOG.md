# Changelog

Newest version first.

## 5.14.0 · Display back to 5.10.9

- The page looks and reads as in 5.10.9 again: every panel shows one delivery day from 00:00 to 24:00, without the evening before, and the renewables and load panels, the tiles and their labels are the original ones. The night view of 5.13.0 mixed two days: when an area had delivered nothing since midnight, the tile showed the evening before next to an empty chart.
- What makes data arrive sooner stays: panels are no longer blocked by one failed request, new data shows at once, the 08:00 forecast is not held back, another day no longer blocks the page.

## 5.13.0 · The night no longer starts from nothing

- At midnight the desk began an empty day: actuals come 10 to 40 minutes after the quarter hour, so five of six tiles showed nothing until about 00:40, and the evening was gone. Today's panels now reach back to 18:00 the evening before. Tiles show the last reported quarter hour, changes and 1 h means run on over midnight, and the charts show the evening until 06:00 with a line at midnight. Figures "since 00:00" still start at 00:00.
- The next four hours of the revision tile run on over midnight in the evening instead of shrinking from 20:00 on.
- The panels of the new day are built shortly before midnight, so they are there at 00:00. Yesterday's last quarter hours are no longer cached for an hour during the night.
- The coloured revision cells from 5.12.0 are gone again. Two of the four rows were empty most of the time (8 to 21 Dec: no cell above 50 MW against 15 minutes ago in 52 % of the daytime and 77 % of the night). The revision tile keeps the one figure that is shown nowhere else, the change in the last hour, and the four boxes are back.

## 5.12.2 · Panels side by side end at the same height

The charts of the shorter panel (renewables or load) now grow to fill it instead of leaving an empty area below.

## 5.12.1 · Changing the day no longer blocks the page

- Another day takes from 20 seconds to 2 minutes the first time, because everything comes fresh from ENTSO-E. Picking a different day meanwhile, "Today" included, waited for that. Now the new day replaces the running load at once; today is there in about a second.
- While a day loads, tiles and panels that still show the day before are dimmed. They used to look like the picked day.
- Requests for other days leave a third of the request budget to today's panels.

## 5.12.0 · How the forecast is changing

- New in the renewables panel: coloured cells for the next four hours, one per quarter hour. They show how the newest forecast has changed against day-ahead and against its state at three earlier quarter hours (at 12:32: 12:15, 12:00 and 11:30), in total or per technology. The revision tile shows the averages.
- For this the four boxes under the renewables charts are gone (most of it is in the tiles), and so are the bullish/bearish markers.
- Fixed: every morning the 08:00 forecast for solar and onshore wind could appear up to an hour late. Offshore arrives about 30 minutes earlier, and the desk took that part for the whole document. It now asks every minute until 11:00, which also catches the last version at about 09:48.
- "Intraday 08:00" is now called "Intraday", because of that last version.

## 5.11.2 · No download for a panel that did not change

After a rebuild with the same content, the new time stamp was visible for a moment before the old one was put back, and an open page could load the panel for nothing. The stamp is now decided before the panel is stored.

## 5.11.1 · A slow request no longer holds up its panel

A request that fails at ENTSO-E takes 20 to 30 seconds to do so, and the panel waited for it: measured after 5.11.0, a border run took 24 to 150 seconds. A panel now waits 8 seconds, is built with the answers it has, and is rebuilt when the late ones arrive.

## 5.11.0 · New data at once, one failed request no longer blocks a panel

- One failed request: ENTSO-E drops single requests (gateway timeouts, several per hour on 21 Dec 2026). A panel is built from up to 66 of them, and one failure discarded the whole panel: borders were rebuilt every 4 to 10 minutes instead of every 2, outages were once 31 minutes old, and the latest forecast disappeared for a minute. Now the failed part keeps its last answer and only that part is requested again after 10, 20 and 40 seconds.
- Age is visible: a part that has not been answered for 3 minutes (borders 5, outages 15) is marked in its tile and in the status line, e.g. "Flows AT as of 20:31". Kept for at most 30 minutes, the latest forecast 2 hours; after that it counts as missing.
- New data at once: the page waits on `/api/watch` (long poll) and shows a rebuilt panel about a second later instead of within 15 seconds.
- Only real changes are downloaded: a rebuild with the same content (about half of them) no longer sends the panel again. The time in the status line is the last check.
- A hidden tab no longer loads anything and catches up as soon as it is visible.

## 5.10.9 · Day-ahead prices when ENTSO-E has none for the day

- On 19 Dec 2026 the system balance panel showed no day-ahead line all morning: the desk got no day-ahead prices from ENTSO-E for the day, while the auction result was out as usual (Energy-Charts/SMARD had all 96 quarter hours).
- Fallback: if ENTSO-E has no complete day, the prices come from Energy-Charts (Fraunhofer ISE; data Bundesnetzagentur | SMARD.de, CC BY 4.0), the same SDAC result. The panel says so ("Day-ahead prices from Energy-Charts/SMARD, ENTSO-E has none"). Only a complete day is used. After 10 minutes ENTSO-E is asked again and replaces the fallback once it has the day.
- A failure is now visible: before, a failed fetch was kept for one minute only, and the panel in between showed neither the line nor a warning. Now "Day-ahead prices (ENTSO-E): no data" stays until a fetch succeeds.

## 5.10.8 · Balancing energy: three lines, split in the tooltip, mFRR as a marker

- Lines: NRV balance (demand), domestic (aFRR + mFRR activated in Germany), across borders (aFRR via PICASSO and IGCC + mFRR via MARI). The hover box lists aFRR and mFRR separately for each line, e.g. "across borders 643 MW · aFRR 459 · mFRR 184" (10 Nov 07:45).
- mFRR no longer has its own line: from 5 Oct to 4 Dec 2026 it was zero in about 99 % of quarter hours (domestic in 40, via MARI in 67 of 5,760). Where it runs, a ▼ sits above the chart.
- Why not a single "across borders" sum without the split: in 33 of the 67 quarter hours with MARI, mFRR ran against the direction of aFRR across the borders and partly cancelled it out in the sum (11 Oct 05:15: +113 and −125 MW, sum −12 MW). The hover box shows both.
- Without netztransparenz access the chart stays as before (aFRR and mFRR as lines), because the cross-border data is missing then.

## 5.10.7 · "Across borders" with mFRR (MARI), own colour

- The line is now called "across borders" and includes, besides aFRR via PICASSO and IGCC, mFRR via MARI (netztransparenz `NrvSaldo/MRLOptimierung`). So: NRV balance ≈ aFRR + mFRR + across borders.
- Own colour (violet, slot 7 of the reference palette, checked against aFRR and mFRR in dark and light mode, including colour vision deficiency) instead of dashed green like aFRR. In the legend it comes after mFRR.
- Why MARI belongs in, even though it is rare: from 5 Oct to 4 Dec 2026 the MARI exchange was non-zero in 67 of 5,760 quarter hours, up to 184 MW; mFRR activated in Germany only in 40 quarter hours, at most 72 MW. So when mFRR runs, it mostly comes from abroad. Example 10 Nov 07:45: NRV balance 693 MW, German aFRR 9 MW, across borders 643 MW (of which 184 MW mFRR via MARI).
- What is left after subtracting: median 43 MW over 60 days. 5.10.6 said this was "mostly primary control"; that is not verified. Per the reBAP model description primary control is part of it; how much is open.
- One more request per minute, about 12 per minute in total against 120 allowed.

## 5.10.6 · aFRR across borders in the balancing energy chart

New dashed line "aFRR across borders": aFRR exchanged with other countries via PICASSO and IGCC (imbalance netting), net, with the sign of the NRV balance (+ = German demand covered from abroad). Source: netztransparenz.de, `NrvSaldo/SRLOptimierung`.

This makes the gap between the NRV balance and German aFRR plus mFRR directly readable. From 20 Nov to 3 Dec 2026 (1,344 quarter hours), subtracting this line left a median remainder of 40 MW, 204 MW before; in 90 % of quarter hours at most 125 MW instead of 512 MW. The remainder is mostly primary control. Example 2 Dec 19:15: NRV balance 651 MW, German aFRR 29 MW, across borders 612 MW. The chart does not show the mFRR exchange via MARI: in the same period it was non-zero in only 1 % of quarter hours.

The series is optional like the control area balances: if it fails, the rest of the panel is unaffected. Cost: one more netztransparenz request per minute, about 11 per minute together with the live box, against 120 allowed.

## 5.10.5 · Minutes as a time range in the live box

Live box tooltips give the minute as a range: "18:52–18:53 · not reported yet" instead of "18:52 · …", matching "reported up to 18:52".

Checked and rejected: removing the NRV line from the balancing energy chart. The gap between the NRV balance and the aFRR plus mFRR activated in Germany is the part balanced across borders (IGCC netting, PICASSO, MARI). From 20 Nov to 3 Dec 2026 (1,344 quarter hours), with an NRV balance of ±300 MW or more, that was a median 79 % of the balance, and in single cases anything from almost nothing to almost all of it: on 2 Dec at 06:45, 666 of 733 MW came from German aFRR, at 19:15 only 29 of 651 MW. Without the line you would only see the German share and think the system was calmer than it was.

## 5.10.4 · Minute values as fast as on netztransparenz

Measured on 4 Dec 2026: a minute value appears in the API 104 to 150 seconds after the minute ends, usually after 120 to 125 seconds, and on netztransparenz.de at the same time. Until now the desk was 10 to 30 seconds later (polling every 30 seconds), plus up to 15 seconds until the page asked.

- From 110 seconds after a minute ends, the server polls every 5 seconds until it is there, otherwise every 30 seconds. The traffic light comes every 30 seconds, and immediately when it is behind the minute values. If netztransparenz hangs for more than 2 minutes, polling drops back to every 30 seconds.
- The page waits on `/api/nrv-live?after=…` (long poll): the server answers as soon as it has a new minute or traffic light, otherwise after 25 seconds with 204.
- Result, measured up to display in the browser: 123 to 124 seconds after the minute ends, 1 to 3 seconds after the API.
- The hatched "not reported yet" area is now drawn up to now in the browser and moved along every 10 seconds, without a request.

`REFRESH_NRV_LIVE_SECONDS` is gone.

## 5.10.3 · Slim live box: one chart with a reporting line, traffic light in the header

The four tiles under the minute chart repeated what the chart already shows and took about 330 px together. The "still open" strip had no time on it, and to its right lay empty future up to the end of the quarter hour.

- The chart shows the hour up to now, 130 px high, no tiles.
- A vertical line marks how far data is reported: "reported up to 00:40 · 3 min delay". Left of it every minute is reported, as a value or as "-" in the ±500 MW band. Right of it, up to now, is hatched, tooltip per minute "not reported yet". If a minute is missing left of the line, it is hatched yellow and listed in the legend.
- The traffic light sits in the header: "traffic light blue · since 23:15", thresholds in the tooltip.

Tests: a day-ahead price test set data to 10:00 of the current day and therefore failed before 10:00; it now takes the first quarter hour of the day.

## 5.10.2 · Live box disappears immediately when switching to another day

If a refresh was running while the day was switched, the live box stayed until the new day had loaded.

## 5.10.1 · New live box: minute chart and traffic light instead of a forecast

The box from 5.10.0 consisted of 30 minute tiles that mostly showed grey dashes: 70 % of all minutes lie between −500 and +500 MW, and for those the TSOs publish no value (60 days to 2 Dec 2026). The direction forecast stood there as a headline although over all quarter hours it was right only 63 % of the time, against 59 % for "always short". In early December the system was short in 76 % of quarter hours, a regime the model was not trained on. The live hit rate "13 of 13" rested on too few cases.

Now:

- A chart of the last hour per minute, with the sign of the system balance below (+ long, − short). The ±500 MW band is a grey area, minutes not yet published are shaded.
- The TSOs' NRV traffic light (blue up to ±500 MW, green up to 60 %, yellow up to 80 % of the dimensioned balancing reserve, red above), with a scale from long to short and how long it has been in that state.
- The current and the previous quarter hour in numbers: minutes short, long and in the band, the strongest minute.
- How fresh the minute values are.

The forecast is off the page. The model and `scripts/nrv_direction_fit.py` stay; the hit rate can be recomputed from the minute data at any time. It only comes back if, after training, it clearly beats the usual rate for the time of day and the last published quarter hour over several weeks. The hourly hit-rate job is gone.

On 3 Dec 2026 netztransparenz answered some traffic light requests with a time window shifted one hour back; the latest hour was then missing. The live requests therefore ask up to one hour into the future, which covers the latest minutes in both cases. Two requests every 30 seconds (minute values and traffic light).

## 5.10.0 · Live system state

New box at the top of the system balance panel, only for today and only with access to netztransparenz.de.

- Left: the NRV balance per minute for the previous and the current quarter hour, about 2 minutes delayed, reloaded every 30 seconds. Red short, blue long, grey between ±500 MW: in that band the TSOs publish only "-", no value.
- Right: the next quarter hour that can still be traded within a control area (gate closure 5 minutes before delivery), with a countdown and the probability that the system is short. A direction only shows from 75 %, otherwise "no clear direction".
- Model: logistic regression per lead time on the last 10 minute values, quarter hour within the hour and time of day. Trained on 4 Oct – 2 Dec 2026, tested on the last third (1,913 quarter hours). At gate closure (7 minutes after the latest minute value): signal in 25 % of quarter hours, 80 % of them right; "always short" is at 59 %. The earlier, the rarer a signal: 12 minutes before, 7 %. 30 minutes before, i.e. at cross-zonal gate closure, the model has no predictive power; before 22 minutes the box therefore shows nothing.
- Quarter-hour values of the NRV balance do not improve the forecast and are not used.
- The hit rate in the box only counts quarter hours after the training period, over at most 7 days, recomputed hourly.
- System state, not a trading recommendation: deliberate balancing group deviations are not allowed in Germany.

New: `GET /api/nrv-live`, `app/nrv_direction.json` (weights), `scripts/nrv_direction_fit.py` (refit from netztransparenz.de, needs numpy). Cost: one netztransparenz request every 30 seconds, plus three per hour for the hit rate. Tests: 13 new in `tests/test_nrv_live.py`.

## 5.9.5 · Day-ahead price comes back faster after an error

After the 5.9.4 deploy the price line was missing because a single A44 request failed and the next attempt only came 15 minutes later. While prices are missing, the desk now retries every minute. A day that is already fully loaded stays as it is after an error.

## 5.9.4 · Day-ahead forecast: documented forecast states

The methodology now names every forecast state the TSOs state themselves: TenneT wind 8:00, 50Hertz wind and solar 9:00, each published at 18:00. For the other forecasts the state is not verified. The day-ahead forecast remains an established, freely available reference for the original day-ahead expectation, not a picture of the consensus the market traded.

## 5.9.3 · Day-ahead forecast described precisely

The methodology said: "Forecast from the day before, 18:00 – what the day-ahead auction priced in." Neither part was right. 18:00 is the publication deadline (SMARD: "by 6pm each day"), not the forecast state; the auction closes at 12:00. According to the TSOs, though, the wind forecast is a state from before the auction: TenneT "estimated at 8 a.m. … published daily at 6 p.m.", 50Hertz "those of 09:00 hrs the previous day … publication … at 18:00 hrs". For solar, and for Amprion and TransnetBW, no state could be found. The load forecast (A65) must be published no later than two hours before the day-ahead auction closes, under Regulation (EU) 543/2013. New: "published by 18:00, for wind a state from before the auction; best freely available approximation of the expectation at the auction, not the market consensus". The data does not change.

## 5.9.2 · Physical cross-border flows every 2 minutes

- The cross-border job runs every 2 minutes instead of 4. Physical flows (A11, 22 requests) come on every run, total schedules (A09 A05) on every second one (180 s in the cache; an answer up to 60 s late still expires in time), day-ahead schedules hourly as since v5.9.1. A run without schedules: 22 requests, 12–16 s.
- New cross-border flows therefore reach the page about a minute earlier on average. ENTSO-E itself publishes them 23–34 minutes after the quarter hour (measured 1 Dec 2026).
- Cost: about 30,300 instead of 22,300 ENTSO-E requests a day while the page is awake (about 36,000 outgoing requests including netztransparenz). Peak about 80 requests per minute against 400 allowed (the desk throttles at 300). Memory for all jobs 72 MB of 512 MB; one cross-border run 0.15 s CPU (measured locally).

Tests: 2 new in `tests/test_fixed_docs.py` (schedules every second run, errors are not reused).

## 5.9.1 · Faster on the page, with fewer requests

Measured on 1 Dec 2026, 18:15–18:44, on the live page (5.9.0) against the sources themselves:

| Data | Source publishes after the quarter hour ends | Desk after that |
|---|---:|---:|
| NRV balance (netztransparenz) | 7–8 min | 10–32 s |
| Wind onshore (ENTSO-E) | 24–31 min | 37–50 s |
| Load (ENTSO-E) | 39–46 min | 58–91 s |
| Cross-border flow AT (ENTSO-E) | 24–31 min | 49–51 s |

On top came up to 30 s until the browser asked. Most of the delay sits with the sources; on the desk side there was still something to gain:

- **Fixed documents from the cache.** Day-ahead forecasts (A69 A01, A65 A01), the 08:00 state (A40) and the day-ahead schedules (A09 A01) no longer change once they cover the whole day. They then stay in the cache for 1 h (so a rare late correction arrives within an hour) instead of being fetched every 2 or 5 minutes. Per run: renewables 2 instead of 4, load 1 instead of 2, cross-border 45 instead of 66 requests. Checked: the same series with and without the cache.
- **In parallel instead of one after another.** Renewables fetched four documents in sequence; on slow days a run took up to 266 s (measured), longer than its interval. The requests now run at the same time (one run 18 s), same for load.
- **Shorter intervals, fewer requests.** Renewables and load every minute (instead of every 2), cross-border every 4 (instead of 5), power plants every 10 minutes (instead of 15). ENTSO-E requests per day while the page is awake: about 22,300 instead of 24,100.
- **Browser.** Checks every 15 instead of 30 s (only a few bytes; panels only load when they are new). The next check is a clock time, not a number of ticks: browsers run timers in background tabs only once a minute, so the 30 s became about 6 minutes there. Back in the tab, phone unlocked or back online: check immediately. A desk left open over midnight jumps to the new day instead of showing the previous day frozen; a day picked on purpose stays.

Tests: 8 new in `tests/test_fixed_docs.py` (complete/incomplete, a short series keeps the document open, no data is not cached, which documents are cached, renewables requests run concurrently).

## 5.9.0 · Day-ahead price next to the reBAP

- **Day-ahead in the reBAP chart.** Price of the coupled day-ahead auction (SDAC) for DE-LU per quarter hour, dashed like every day-ahead line on the desk. Source ENTSO-E A44. For DE-LU ENTSO-E delivers two series: sequence 1 is SDAC (15 Oct 2026: equal to the spot price on netztransparenz.de in 96 of 96 quarter hours), sequence 2 another auction (2 of 96 equal). Hourly before 1 Oct 2025; an hourly price then applies to its four quarter hours.
- **Day-ahead metric** with "reBAP − DA" for the same quarter hour as the reBAP next to it.
- **No extra load on the minute cycle.** The price is fixed from about 13:00 the day before. The slow lane fetches it (one request), then it stays in the cache for 6 hours; the system balance only reads the cache, so a slow ENTSO-E (30 s on 1 Dec 2026) never holds it up. After a restart the line appears with the next minute at the latest. If the price is missing or the request fails, the panel stays as before.
- **Price axis against outliers.** A reBAP of 6,742 €/MWh (9 Oct 2026) or −6,643 €/MWh (6 Apr 2026) squashed the rest of the day into a flat line. The axis now covers most of the values: the 10–90 % range of reBAP and day-ahead, extended on each side by 1.5 times that range (at least 50 €/MWh). Only what goes beyond is cut: the line leaves the chart, a ▲/▼ marks the quarter hour at the edge, the header names the extreme value with time and count, and the hover box shows the real value. On normal days this does not kick in (1 Dec 2026: axis as before). Hidden lines do not count.
- Negative numbers now use a real minus sign everywhere (before "-38" next to "−375").

Tests: 10 new in `tests/test_day_ahead.py` (sequence choice on the real document, compressed and hourly curves, cache, errors, system balance without an ENTSO-E request, prices catching up).

## 5.9.0 · A late control area no longer freezes the page

**Why.** ENTSO-E only publishes the German total for generation (A75) and load (A65) once all four control areas have delivered. On 26 Oct 2026 Amprion's solar actuals were missing from midnight until at least early afternoon; on 10 Nov 2026 Amprion delivered nothing from 09:45: solar, onshore wind, load and residual load stood still for more than five hours while 50Hertz, TenneT and TransnetBW were less than an hour old. The status bar meanwhile said "All sources complete".

- **A warning instead of a green tick.** `quality` only says whether series exist. New is `freshness.stale`: if the official actuals for the current day are older than 90 minutes (`STALE_ACTUAL_MINUTES`), the status bar turns yellow and names the missing control area and the time. For cross-border flows, the tile lists the borders without current values.
- **Bridge (`app/gapfill.py`).** The German total is exactly the sum of the four control areas (20 Oct – 9 Nov 2026, 2,020 quarter hours, A75 solar/onshore/offshore and A65, actual and day-ahead: maximum deviation 0.0 MW). If the official total is older than 75 minutes (`GAPFILL_AFTER_MINUTES`), the desk queries the control areas one by one. If all have delivered, their sum is the value. If exactly one is missing, it is estimated; if two are missing, the gap stays.
- **Estimating the missing control area.** Wind and load: its own day-ahead forecast plus its last known error, decaying with e^(−h/8 h). For wind and solar the day-ahead error of the other control areas takes over to the same degree, scaled to the size of the missing one; not for load, where the neighbours' error does not carry over (checked, worse than without). Solar with netztransparenz access: their 15-minute "Hochrechnung" (extrapolation) for the control area times the ratio ENTSO-E/extrapolation over the 24 hours before the gap. If the extrapolation goes silent together with the control area (Amprion solar in the night to 1 Dec 2026: ENTSO-E and netztransparenz both without values from 30 Nov 23:15), the method without netztransparenz applies to the whole gap; at night that is 0 MW.
- **What the netztransparenz extrapolation is – and what it isn't.** It only contains the EEG volumes the TSOs market themselves, not total generation: for solar 26–68 % depending on the control area (ratio ENTSO-E/extrapolation, median 1.5–3.9; for Amprion between 1.48 and 1.68 on 21 days; r > 0.996 per quarter hour), for wind about 1 %. It does not work as a replacement for the total, but it does as a real-time shape of a control area's solar output. For wind it is useless (RMSE 0.8–1.0 GW, worse than the forecast).
- **Labelling.** Official series stay unchanged (`… Actual`); the bridged quarter hours are kept separately in `… Actual Fill`. In the interface: a dotted continuation of the actual line, lighter bars on a grey band, "≈" and "Amprion estimated" in the tile, a note under the chart. Metrics `kpi.estimated`, `kpi.official_as_of`, `freshness.filled_through` and the `gapfill` block (who has been missing since when, method per technology). The official value replaces the preliminary one as soon as it arrives.
- **Safeguards.** Before any bridging, the control areas must match the official total at the latest common quarter hour (±0.2 %); otherwise a control area has been missing for longer than the query window and nothing is built. A failed query never counts as "not delivered". If the bridge fails on ENTSO-E, the last successful one stays valid for up to 30 minutes. After 24 hours of silence nothing is estimated anymore. Past days are never bridged.
- **Cost.** Only while the total is stuck: 4 queries (control areas) plus 1 per missing control area (its forecast) per panel and refresh, with access 1 query at netztransparenz. `GAPFILL=0` turns the bridge off; the warning stays.

**Replay** (`scripts/gapfill_backtest.py`, 20 Oct – 9 Nov 2026): for every control area, every technology and 455 gap starts (hourly), the control area's values are hidden and the total is rebuilt with the same code as in production. RMSE of the German total in MW by hours of silence. "DA only": the same error if you simply take the missing control area's day-ahead forecast (the obvious alternative; does not depend on gap length). "Signal" is the spread of the real day-ahead error, i.e. the quantity the tile shows.

| Hidden | Quantity | Method | 1 h | 2 h | 4 h | 6 h | 12 h | 24 h | DA only | Signal |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Amprion | Solar (daylight hours) | netztransparenz × ratio | 202 | 211 | 221 | 226 | 226 | 220 | 679 | 1856 |
| Amprion | Solar (daylight hours) | without netztransparenz | 346 | 544 | 675 | 664 | 674 | 685 | 679 | 1856 |
| Amprion | Wind onshore | forecast + error | 221 | 335 | 448 | 493 | 534 | 538 | 625 | 1684 |
| Amprion | Load | forecast + error | 830 | 877 | 992 | 1041 | 1126 | 1184 | 1211 | 1778 |
| Amprion | **Wind + solar** | combined | 253 | 353 | 455 | 499 | 540 | 542 | 736 | 2229 |
| Amprion | **Residual load** | combined | 895 | 986 | 1140 | 1212 | 1306 | 1355 | 1386 | 2688 |
| 50Hertz | Wind + solar | combined | 322 | 451 | 566 | 604 | 607 | 607 | 745 | 2229 |
| TenneT | Wind + solar | combined | 521 | 743 | 954 | 1037 | 1045 | 1062 | 1387 | 2229 |
| TransnetBW | Wind + solar | combined | 130 | 153 | 172 | 176 | 174 | 167 | 306 | 2229 |
| 50Hertz | Residual load | combined | 477 | 703 | 940 | 1075 | 1214 | 1276 | 1288 | 2688 |
| TenneT | Residual load | combined | 682 | 987 | 1294 | 1458 | 1639 | 1671 | 2120 | 2688 |
| TransnetBW | Residual load | combined | 205 | 291 | 377 | 409 | 435 | 450 | 607 | 2688 |

How to read it, and the limits:

- With Amprion missing, the error of the wind-and-solar total is 11 % (1 h) to 24 % (24 h) of the signal. A deviation of 300 MW can no longer be told apart from zero after a four-hour gap; one of 2 GW can.
- Residual load is much coarser (33–50 % of the signal), because a control area's load cannot be derived from the others. It is a pointer, not a measurement.
- **Against "DA only":** in the first hour the estimate is 1.5 to 3 times more accurate (least for load), solar with netztransparenz about three times all day. After that the lead shrinks: Amprion solar without netztransparenz is level with the forecast after about four hours, and for Amprion and 50Hertz load and residual load are level after 24 hours too; for TenneT and TransnetBW residual load stays a good 20 % better. Some quantities end up slightly above after 24 hours (50Hertz: solar without netztransparenz 776 instead of 721 MW, wind 620 instead of 582 MW; not in the table); the wind + solar totals stay below everywhere.
- If TenneT is missing (43 % of onshore wind, most of offshore wind), the error stays largest, about 1 GW after four hours, but below TenneT's own forecast. Offshore has only two control areas, so there is no cross-check there.
- **First real case, 1 Dec 2026:** Amprion solar was missing on ENTSO-E and netztransparenz from 30 Nov 23:15 into the afternoon, so the method without netztransparenz applied. Against the values delivered later: error of the German solar total 163 MW (33 daytime quarter hours 08:00–16:00), at most 377 MW; Amprion's forecast alone would have had 118 MW. At 12:00 the tile would have shown +1.19 GW above day-ahead; the real figure was +1.03 GW.
- The sample is three autumn weeks. When direct marketers curtail solar at negative prices while the plants on fixed feed-in tariffs keep running, the ratio to the netztransparenz extrapolation shifts. That happens mostly in summer and is not checked here.
- The table is in-sample: the decay time (8 h out of 2/4/8 h) and the method per quantity (cross-check yes for wind and solar, no for load; netztransparenz yes for solar, no for wind) were chosen on this sample. Expect somewhat larger errors on new data.

Tests: 29 new in `tests/test_v59.py` (estimator, safeguards, both panels against a mocked ENTSO-E, fallback on errors).

## 5.8.11 · "No notices" instead of "no data"

When ENTSO-E answers "No matching data" for a notice type, there simply are no such notices in the period (Belgium on 1 Dec: no unit notices, only generation unit notices). That always counted as complete, but showed up as a yellow "no data" chip. Now: ✓ "no notices", no chip.

## 5.8.10 · Power plants recomputed against ENTSO-E

Checked on 1 Dec 2026 with a separate script directly against the ENTSO-E API (own request, own XML parsing), for 30 Nov and 1 Dec:

- **Renewables, load, residual load, all 11 borders** (physical, DA schedule, total schedule and the three sums) and **unavailable capacity** in DE-LU, FR, NL and BE: identical in every quarter hour, 0 deviations. The 25-hour day of 25 Oct as well.
- **Notice table:** every row found 1:1 in the latest revision of the raw notice (unit, nominal capacity, available capacity, period, revision).

One bug came out of it: if an operator reports more available capacity than nominal (COO 1 T on 30 Nov: 173 MW available with 158 MW nominal, probably an outdated nominal value), that counted as "capacity unknown". Belgium therefore showed "⚠ incomplete" all day, the header said "Power plants incomplete", and the sum and Δ15/30/60 min were missing. The values themselves were correct. Now available ≥ nominal counts as 0 MW unavailable; "unknown" only remains where the nominal capacity is missing.

## 5.8.9 · Past days don't say "now"

- If a day other than today is selected, the tiles say "latest" instead of "now", "whole day" instead of "since 00:00" and "reBAP on the day" instead of "reBAP today".
- **Switching days:** a day selected while another day is still loading is loaded afterwards (before, it was silently dropped); answers for a day that is no longer selected are ignored, and every chart draws on the day its data belongs to.
- **ENTSO-E fallback:** values from ENTSO-E are called "preliminary" before settlement, no longer "official".

## 5.8.8 · System balance and reBAP straight from the TSOs

Checked on 1 Dec 2026: ENTSO-E publishes the same numbers for Germany as netztransparenz.de, only later. A86 × 4 equals the NRV balance with the opposite sign (30 Nov: all 96 quarter hours, mean deviation 1 MW), A85 equals the AEP estimator (at most 0.005 €/MWh). netztransparenz has the settled reBAP weeks earlier: for 10 Nov, ENTSO-E still showed the estimate on 1 Dec, a mean 15.5 €/MWh and up to 224 €/MWh off the settled price. So the sentence "preliminary until the official ENTSO-E value is available" was wrong.

- **Source:** system balance (= −NRV balance), reBAP and aFRR/mFRR now come only from netztransparenz.de, every minute with 4 small requests; the 34 ENTSO-E requests per run are gone. ENTSO-E (A86, A85, A24) stays as the fallback without netztransparenz access or when the NRV balance is missing there, then at most every 3 minutes.
- **Operational → settled:** for days at least two days old, the dashboard also loads the quality-assured values (NRV balance, aFRR/mFRR, settled reBAP) and replaces the operational ones quarter hour by quarter hour. Tiles and chart headers say "operational", "estimate" or "settled".
- **Whole delivery day:** all charts show 00:00–24:00. Shortly after midnight two quarter hours are no longer stretched across the full width, and stacked panels share the same time axis.
- **y-axis:** no more forced whole numbers; a narrow range (reBAP 188–190 €/MWh) shows 188.5 instead of 189 twice.
- **Wording:** load panel "grid load" instead of "power consumption"; power plants "unavailability notices on ENTSO-E, for DE-LU, France, the Netherlands and Belgium" instead of "market notices (REMIT), Germany and neighbours".
- **netztransparenz:** one retry on server errors (5xx); if the operational request fails, the quality-assured values alone are enough.

## 5.8.7 · Three refresh lanes instead of one queue

Measured on the evening of 30 Nov 2026: a full pass over all panels took 4–6 minutes, almost all of it waiting on ENTSO-E (system balance 70–100 s, cross-border 86–108 s, renewables up to 108 s), but under 1 s of compute. Because everything ran in sequence, the system balance came every 5.4 minutes instead of every 3, and the five small netztransparenz requests (NRV balance, aFRR/mFRR, AEP estimator) waited each time for 34 ENTSO-E requests.

- **Three lanes, one thread each:** netztransparenz alone (every minute), renewables and load (every minute since v5.9.1, 3 ENTSO-E requests in parallel), the big ENTSO-E fetches (system balance documents every 3 minutes, cross-border every 2 since v5.9.2, power plants every 10 since v5.9.1). A slow ENTSO-E answer no longer holds up another lane.
- **System balance in two parts:** the ENTSO-E part and the netztransparenz part are fetched and stored separately; the panel is built from the latest state of both. The minute fetch only rebuilds it when netztransparenz has new values. Neither part can reset the other to an older state.
- **Result (local, 30 Nov 22:56–23:06):** netztransparenz every 63 s, renewables and load every ~2 min, system balance documents every 3–3.5 min; new NRV values were in the panel at most a good minute after publication. Compute ~4 s in just under 10 min (including startup), memory ~125 MB.
- **Load on the sources:** ENTSO-E about 30 requests per minute (desk limit 300, ENTSO-E blocks from 400), netztransparenz 5 per minute (2 per second and IP are allowed).
- **Variables:** `REFRESH_BALANCING_NTP_SECONDS` (60, new), `REFRESH_RENEWABLES_SECONDS` / `REFRESH_LOAD_SECONDS` (120, previously 300), `REFRESH_BALANCING_SECONDS` (180), `REFRESH_BORDERS_SECONDS` (300), `REFRESH_OUTAGES_SECONDS` (900). `/health` shows the lanes under `refresh_lanes`.

## 5.8.6 · Power plant availability uses the full width

- The time axis is fixed to the day. Before, Plotly extended it until the zone labels fit into the chart; on a phone it reached into the next morning and the day took only two thirds of the width. The labels now sit in the right margin.

## 5.8.5 · Own hover box

- **Box:** the dashboard now draws the hover box itself instead of Plotly. Every row has the same line or bar symbol as the legend, with colour and dash style (actual solid, day-ahead dashed); values are right-aligned. Before, the symbols were thin text characters, on some systems barely coloured.
- **Linked hover:** when moving into the next quarter hour, the box in the partner chart briefly disappeared and only came back on the next mouse move. Plotly sent an "unhover" on the switch; that no longer happens.

## 5.8.4 · Quarter hour as a time range, linked hover, values on the phone

- **Range instead of point in time:** the tooltip names the delivery quarter hour, e.g. "30 Nov, 13:00–13:15 CET", like ENTSO-E and EPEX.
- **Highlight:** the quarter hour under the mouse is shaded as a narrow band instead of marked with a dashed line.
- **Linked:** charts in one panel show the same quarter hour: residual load and deviation, load and deviation, system balance, reBAP and balancing energy. If a chart has no value there, it stays empty.
- **Phone (touchscreen):** no more floating box. Tapping or swiping sideways shows the range and values in the chart header next to the legend entries; swiping vertically scrolls the page. The slots for the values are always reserved, so the chart does not jump. Tapping outside hides the values. In exchange, drag-to-zoom is gone on phones.

## 5.8.3 · Hover line at the start of the quarter hour

- **Hover:** line and box sit at the start of the quarter hour again, not in its middle. The tooltip still shows the quarter hour under the mouse, across the whole step.
- **No values, no tooltip:** in gaps and right of the last value no tooltip appears anymore; before, it jumped to the nearest value, such as the last bar.

## 5.8.2 · Every quarter hour in its place

- **Bars:** the deviation bars fill their quarter hour (t to t+15), flush with the step lines above. Before, Plotly placed "above forecast" and "below forecast" side by side: the "above forecast" bar for 14:00 sat on 13:53–14:00, i.e. in the 13:45 slot.
- **Tooltip:** it always shows the quarter hour under the mouse, also on the right half of a step; before, it already jumped to the next one there. In return the hover line sat in the middle of the quarter hour (back at the start in 5.8.3).
- **Axis:** the last quarter hour is fully visible, no longer just half of it.
- **Power plant availability:** the zone labels sit after the end of the line, no longer on it.

## 5.8.1 · Tooltips show only the quarter hour's values

- **Bug:** the shared tooltip of the line charts took, for every line, the nearest point within 20 pixels. If the actuals ended at 14:00, their 14:00 value also showed in the tooltip at 14:15, 14:30 and 14:45, on phones even longer. Same for gaps in the middle of a series. The data itself was correct.
- **Now:** the tooltip is built per quarter hour from exactly its values; if a value is missing, the row is missing. Applies to all line charts.
- **Drawing:** every step line also draws the step of its last quarter hour and breaks at missing quarter hours instead of carrying the last value forward.

## 5.8.0

- **German / English.** "EN"/"DE" switch in the header: on desktop to the right of the theme button, on phones in the title row (the control row keeps room for the date). Without a saved choice the browser language decides (German → de, otherwise en). The choice is stored in the browser and applied before the first paint – no flash of the other language.
- **How:** static text sits in the page in both languages (`data-lang`, CSS shows one), attributes and select lists via `data-en-*`, generated text from a dictionary (`TXT`, German and English per key). Numbers, date and time follow the language (1.000,5 / 1,000.5; MESZ / CEST), in the charts too.
- **Small phones:** the date stays fully readable down to 320 px width; tapping the date opens the calendar.

## 5.7.1

- **reBAP as current as netztransparenz.** ENTSO-E A85 is 1:1 the TSOs' AEP estimator (checked live on 27/28 Sep 2026: 171 quarter hours, max. 0.005 €/MWh rounding), but on the evening of 28 Sep it arrived more than an hour later. Quarter hours after the last A85 value now come straight from the AEP estimator on netztransparenz.de (`NrvSaldo/AepSchaetzer/Betrieblich`). The metrics `price_source` and `price_ntp_points` show where the latest value came from.
- **Methodology with numbers:** preliminary system balance against the official A86 value, 26–28 Sep 2026: 262 of 267 quarter hours within 10 MW (mostly 0), five outliers (Amprion) of 100–170 MW.

## 5.7.0

- **One style for all panels.** Every chart has its own header with title, unit and colour key (real line patterns as SVG). The keys are toggles: one click hides the series and shows it again (e.g. FR in the power plant chart). No more Plotly legends lying over the data on phones – the headers wrap like text.
- **Descriptions in one sentence, without codes.** A75, A09/A05, A80/A77 and the like sit collapsed per panel under "Sources & methodology". Status chips only for problems, the full status in the methodology. German terms (fuels, data status, "Day-Ahead" instead of DA in charts).
- **Subplots as separate charts with a shared time axis.** Dragging zooms the time (x only), the charts of a panel zoom together, double-click resets. The zoom survives refreshes.
- **Balancing energy with the NRV balance again:** NRV balance (total balancing need, dotted), aFRR and mFRR in one chart, all with the German sign convention + = upward regulation. mFRR is always shown, even when it is zero.

## 5.6.0

- **System balance tidied up.** One quantity, one sign, one unit: the bars show the system balance in MW (A86 MWh × 4, + = long). The separate NRV line is gone – it was the same quantity with the opposite sign. Instead, the bars take the freshest source per quarter hour: official A86, otherwise the control area balance per control area, otherwise the NRV balance (checked live: NRV = sum of the control area balances, max. 3 MW deviation). Preliminary quarter hours sit in a subtle "preliminary" band.
- **No legend, no codes in the text.** Every subplot labels itself (title, unit, colour key). The description is one sentence; sources, delays and special cases sit collapsed under "Sources & methodology". Status chips only appear for problems.
- **Tiles:** system balance now, reBAP now, reBAP today (avg/max/min), balancing energy now (aFRR/mFRR). mFRR is only drawn if it was activated that day.

## 5.5.0

- **Compact header:** "Refresh" is now a ↻ icon (reloads the page; the server fetches the data in the background anyway), "Auto" is called "Live". The status line only shows "as of hh:mm" and, if needed, the affected panels by name; countdown and details are in the tooltip. On phones, date, today, live, ↻ and the theme button stay in one row.
- **Power plant availability in one chart:** DE-LU, FR, NL and BE as four lines in a fixed colour order (like the table above), names right at the end of each line, tooltip with all zones in MW. The zone switcher is gone.
- **Charts on phones:** the legend sits above the chart instead of on the data, and the card grows by the legend's height. Time axis without rotated or clipped labels. Rotating the phone redraws.

## 5.4.1

- Preliminary bars without hatching and without extra bar traces: pale fill with a border in the same colour; the regular bars keep their width and position.
- Tooltips of all MW lines with a unit ("37,242 MW" instead of "37,242").
- Power plant chart: "Unavailable capacity DE-LU" instead of "DE-LU unavailable" (read like "no data").

## 5.4.0

- **Preliminary system balance from netztransparenz.** The A86 total waits for the slowest TSO (usually TenneT, median 33 min). The TSOs publish the same value earlier as the control area balance on netztransparenz (TenneT median 16 min). Checked live: A86 = −control area balance ÷ 4, exact for 50Hertz, TenneT, TransnetBW, r = −0.989 for Amprion; sample 25 Sep 21:00: preliminary 67.35 MWh, later A86 67.24 MWh. The missing control areas of the latest quarter hours are filled in from it and shown as pale bars with a border ("preliminary") – same width and position as the other bars; once A86 is complete, it replaces the values. The hourly average includes them (marked with *). The A86 metric itself stays pure ENTSO-E.
- **Switch off without code:** set `NTP_IMBALANCE_NOWCAST=0` in Render under Environment – the bars then show only official A86 values (from v5.6 without the NRV line; the "system balance now" tile still uses the NRV balance).

## 5.3.0

- Light/dark switch at the top right. Without a click the page follows the operating system; a choice is stored in the browser and applied before the first paint (no flash). Charts switch colours along with it.

## 5.2.1

- Browser icon (SVG, PNG 32 px, Apple touch 180 px, `/favicon.ico`) and copyright line in the footer.

## 5.2.0 · Data freshness

Measured on 25 Sep 2026 around 18:25: the sources appear with very different delays after the quarter hour ends – netztransparenz NRV balance/aFRR ~10 min, A86 per TSO 10–40 min (the German total waits for the slowest, usually TenneT), reBAP ~25 min, renewables actuals and physical flows ~40 min, load actuals ~55 min. On top of that, v5.1 reloaded the whole day whenever a cache expired (114 requests, 20–60 s wait for the first visitor) and added up to 10 min of cache to the delay.

- **Background refresh.** A server thread keeps the current day warm: system balance/reBAP/netztransparenz every 3 min, renewables, load and borders every 5 min, power plants every 15 min – strictly one after another, so as not to block 0.1 CPU (Render free). Visitors always get the latest state immediately (response time ~10–20 ms instead of 20–60 s). Status under `/health` (`refreshed`, `refresh_errors`).
- **Glitches don't make things worse.** If a fetch returns a worse result than before (e.g. "complete" → "partial" because of an ENTSO-E hiccup), the previous state stays for up to 30 min – with its real age.
- **"System now" from the freshest source.** A86 × 4 and −NRV balance are the same quantity (live r = −0.993 to −0.999). The tile takes whichever is newer; that is usually the NRV balance, 15–30 min ahead of the A86 total. A86 sits next to it as confirmation.
- **Data age per tile** ("MTU 17:30 · 40 min old", updates live). The top now shows "server state" instead of the time of the browser's request.
- **The browser only loads what changed.** The page asks `/api/freshness` every 30 s (cache only, no upstream request) and loads only panels the server has rebuilt.
- **System balance panel in parallel:** aFRR, mFRR, A85, A86 and netztransparenz at the same time instead of one after another (measured 65 s → 16 s on a cold start).
- **gzip + browser cache:** JSON panels ~10× smaller, Plotly 4.8 MB → 1.5 MB and one day in the browser cache with `?v=`.
- **Running on Render free:** an uptime monitor should call `/health` every 5–10 min, otherwise the service falls asleep after 15 min and the background thread with it. A service running around the clock needs 720–744 of the 750 free hours per workspace.

New optional variables: `BACKGROUND_REFRESH` (default `1`), `REFRESH_BALANCING_SECONDS` (180), `REFRESH_RENEWABLES_SECONDS` / `REFRESH_LOAD_SECONDS` / `REFRESH_BORDERS_SECONDS` (300), `REFRESH_OUTAGES_SECONDS` (900), `STALE_MAX_SECONDS` (1800).

## 5.1.0

Domain fixes after checking against the ENTSO-E *Detailed Data Descriptions* v3r4, the netztransparenz.de API documentation v1.14 and the reBAP model description:

- **System balance (A86) strictly per TR 17.1.H.** Only balance D (businessType A19) counts. TR 17.1.H provides for a second value (MV − SV); another time series in the document would otherwise be added in silently. `flowDirection` is mapped explicitly: A01 = surplus (+, long), A02 = deficit (−, short), A03 = balanced (0). Unknown or missing codes are dropped and reported under `sources.A86.ignored` instead of being guessed as positive. Values in MW (MAW) are converted to MWh.
- **Revisions that flip direction.** Until now the direction was part of the revision key. If a revision flipped an MTU from long to short, both values stayed and were netted. Now the latest revision replaces the MTU completely.
- **reBAP marked as preliminary.** Values from the same day are operational estimates; the settlement price comes later, quality-assured. The app reads `docStatus` (A01 preliminary, A02 final, X01 estimated) and shows "preliminary" until final is reported.
- **Cross-border flows named correctly.** "Unplanned" is now "phys. − schedule". Per TR 12.1.F, commercial schedules contain no redispatch/countertrading, no balancing energy, no emergency assistance. Per border, loop and transit flows dominate (at Core borders the schedule is a computed split of the net positions). In the sum, loop flows cancel out; per the live check (below), what remains is a mix of countertrading, balancing energy and publication inconsistencies – context, not a trading signal.
- **1 h average next to the latest MTU.** Per TR 16.1.B/C the latest actuals are extrapolations and get updated with metered values. Renewables deviation, residual load surprise and system balance therefore also show the mean of the last four MTUs.
- **Daylight saving change.** The charts plot internally in UTC and label in Europe/Berlin. Before, on the day the clocks go back (e.g. 25 Oct 2026), the two 02:00–03:00 hours lay on top of each other.
- **netztransparenz locally:** the credentials were read at import time, before `.env` was loaded – so locally netztransparenz was always "not configured". Now read at runtime. Render (real environment variables) was not affected.
- **Connection pool** raised to 64 (before 10 with up to ~50 parallel requests → dropped connections and new TLS handshakes).
- **Zero values** in bar charts are no longer assigned to either side (before: 0 = "long" or "above forecast").
- **Operations:** logging of all caught upstream errors (token masked, no tracebacks), longer cache for past days (`ENTSOE_PAST_DAY_CACHE_SECONDS`, default 1 h), container runs as an unprivileged user, GitHub Actions tests, Render only deploys after green tests (`autoDeployTrigger: checksPass`).

### Live validation (23 and 24 Sep 2026, real ENTSO-E and netztransparenz data)

- `scripts/live_smoke.py`: 57 independent XML comparisons, 5,376 points, all without deviation.
- A86 is published by all four control areas as businessType **A19**, direction **A01/A02**, unit **MWH**, docStatus **A01** (preliminary).
- A86 (×4 → MW) against the NRV balance: **r = −0.993 / −0.999**, maximum exactly at lag 0, mean residual 3–20 MW. Sign and time axis are right.
- ENTSO-E A85 on the same day = the **AEP estimator** on netztransparenz.de (96/96 quarter hours identical).
- Borders, sum "phys. − schedule": mean +80 and +570 MW, standard deviation 1.1–1.4 GW, correlation with the NRV balance only 0.13–0.21. Countertrading DE→DK1 up to 2.2 GW. HVDC borders (DK2, SE4) ≈ 0 as expected.

## 5.0.0

- **Fixed comparison against DA for the renewables forecast error.** Until now the baseline changed during the day from DA via ID to the current forecast (A18). For past quarter hours A18 is almost a nowcast. On 22 Sep 2026 the mean error against A18 was 557 MW, against DA 1,213 MW. Now DA is fixed; the comparison against the ID state is shown separately.
- **Cross-border flows with the total schedule (A09, contract type A05).** The difference "physical − DA" mixed intraday trading and loop flows (example PL on 22 Sep: DA +1,139 MW, physical −18 MW). DA, intraday cross-border and unplanned flows are now shown separately, per border and as a sum. Borders with 0 MW all day (e.g. NordLink) are flagged instead of passing as "ok".
- **Power plants: A77 gap closed.** Until now, production unit notices (A77) were dropped as soon as a zone had any generation unit notices (A80) at all. Plants that only report at production unit level (wind farms, many CCGTs) were missing as a result. A77 notices are now added when there is no A80 notice for the same plant. Double counting is ruled out via the plant's ID.
- **Power plants: signal instead of stock.** The focus is on DE-LU. New are the share of unplanned outages, the change since yesterday per zone and a list of new or changed notices from the last 24 h (by publication time). The old sum across four countries, 56 GW, was almost all stock: 70 % outages of 30 days or more, including 23 GW of French nuclear in maintenance.
- **Balancing energy.** If netztransparenz.de is configured, the NRV balance and aFRR/mFRR are fetched for all of Germany, including Amprion. Without those credentials the dashboard shows the ENTSO-E sum of the three publishing control areas and labels it explicitly as "without AMPRION". If the long and short prices are identical, the reBAP is drawn as one line.
- **Safeguards.** `?day` is limited to 2015 through today + 2 days, because every new date costs about 115 ENTSO-E requests. `/health` reports whether basic auth is active, and the interface shows a visible warning when the page is public.
- **New interface:** a signal bar, separate charts instead of dual axes, tables per border and zone, light and dark mode, and a phone layout.
- **Removed:** the "document created" time on the forecasts was really the request time and therefore misleading.
