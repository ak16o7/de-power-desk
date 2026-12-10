# Updating the existing Render service

> **v5.8 → v5.9:** no required variables. New: a warning for stale actuals and a bridge for a late
> control area ([CHANGELOG](CHANGELOG.md), 5.9.0). **Turn the bridge off without code:** Render →
> Environment → `GAPFILL` = `0`; the warning stays. Optional `GAPFILL_AFTER_MINUTES` (75) and
> `STALE_ACTUAL_MINUTES` (90). While a control area is missing, each refresh adds about 10 ENTSO-E
> requests.
>
> **v5.3 → v5.4.1:** no required variables. New is the preliminary system balance from
> netztransparenz (only active when `NTP_CLIENT_ID/SECRET` are set). **Back to the old behaviour
> without code:** Render → Environment → `NTP_IMBALANCE_NOWCAST` = `0` → Save; Render restarts the
> service. **All the way back:** on GitHub, click "Revert" in the v5.4.1 pull request and merge the
> pull request it creates, or redeploy the tag `v5.3`.
>
> **v5.1 → v5.2:** no required variables. The service now refreshes the data itself in the
> background. On the free plan an uptime monitor (e.g. UptimeRobot) has to call **`/health`** every
> 5–10 minutes for that – not `/` (that returns 401 when the login is active). Optional:
> `BACKGROUND_REFRESH=0` turns the background refresh off (behaviour as in v5.1);
> `REFRESH_*_SECONDS` and `STALE_MAX_SECONDS`, see `.env.example`. After the deploy: `/health`
> shows `"version":"5.2.0"`, `"background_refresh":true` and after ~1 min all five panels under
> `refreshed`.
>
> **v5.0 → v5.1:** no new required variables. Optional `ENTSOE_PAST_DAY_CACHE_SECONDS` (default
> 3600) and `LOG_LEVEL` (default INFO). If the service is not managed through the blueprint, choose
> "After CI Checks Pass" in Render under **Settings → Build & Deploy → Auto-Deploy**, so that only
> commits with green tests go live.

## First update to v5.0

1. Copy the **contents** of `entsoe-desk-v5.0-web` into the root of the existing repo.
   `Dockerfile`, `render.yaml` and `app/` stay directly in the root. The old files
   `AUDIT-v4.4*.md` and `validation/` can be deleted.
2. Check locally:
   ```bash
   pip install -r requirements-dev.txt
   python -m unittest discover -s tests
   python scripts/demo_server.py      # optional: look at the interface without an API key
   ```
3. In Render, under **Environment**, set:
   - `ENTSOE_API_KEY`: unchanged
   - `DASHBOARD_USERNAME` and `DASHBOARD_PASSWORD`: **strongly recommended**. Without them the
     dashboard is public, and anyone can burn your ENTSO-E quota through `?day=`. Above 400
     requests per minute ENTSO-E blocks the token or IP.
   - optionally `NTP_CLIENT_ID` and `NTP_CLIENT_SECRET` (see below)
   - Deliberately without login (e.g. for testing): leave user and password empty and set
     `DASHBOARD_PUBLIC_OK=true`. The "Public, no login" warning then disappears.
4. Commit and push to the branch Render deploys. Auto-deploy rebuilds; the URL stays the same.
5. Call `/health`. Expected: `version` = `5.2.0`, `configured` = `true`, `auth_enabled` = `true`
   and `netztransparenz` = `true`.
6. `python scripts/smoke_http.py --base-url https://de-power-desk.onrender.com --day <yesterday> --user … --password …`

## netztransparenz.de (optional, but the only way to aFRR for all of Germany)

ENTSO-E has no activation data for Amprion. The total for Germany is therefore only available from
the TSOs themselves.

1. Register for free at https://extranet.netztransparenz.de and create an API client in the
   OAuth manager.
2. Enter the client ID and secret in Render as `NTP_CLIENT_ID` and `NTP_CLIENT_SECRET`.
3. `/health` then reports `"netztransparenz": true`. In the "System balance" panel the source
   "netztransparenz.de" shows `ok`, and the tile shows the NRV balance and aFRR for all of Germany.

**Check locally before deploying (1 minute):**

```bash
NTP_CLIENT_ID=… NTP_CLIENT_SECRET=… python scripts/ntp_check.py --day <yesterday>
```

The script reports whether the token works, which URL form the API accepts, what the CSV header
looks like and which values arrive for Germany. It ends with `RESULT: OK` or the point where it
gets stuck. The secret is never printed.

The API documentation is ambiguous about the time range: as a path (`…/Betrieblich/<from>/<to>`)
or as a query (`?dateFrom=…&dateTo=…`). The client tries both and remembers the one that works. If
the operational dataset returns nothing for a day, it takes the quality-assured one. After the
deploy, `/api/balancing` → `sources.NTP.diag` shows per dataset which variant was used (without
credentials). On errors the dashboard falls back to ENTSO-E and shows the error.

## Operations

- A full page build costs about 115 ENTSO-E requests (about 90 before, the total schedule for every
  border is now included). Server cache: 4 min, 10 min for borders and balancing, 15 min for power
  plants. The limiter is per process.
- On the free tier the service sleeps after 15 minutes without requests. The first call after that
  takes 30–60 s, and the cache is empty.
- netztransparenz.de allows 2 requests per second; the client keeps its distance. Repeatedly going
  over the limit gets you blocked for 2 hours.

## Rollback

Redeploy the v4.4.1 commit. There are no migrations, and the new variables are optional.
