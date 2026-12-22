"""Today's panels on a clock (v5.13): the night does not start from nothing.

Actuals come 10 to 40 minutes after the quarter hour. Until v5.12 the desk was
empty from 00:00 on and the evening was gone. Now a panel reaches back to 18:00
the evening before, and the next four hours run on over midnight.
"""
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from app import main as m
from app.revisions import ForecastHistory

UTC, BERLIN = m.UTC, m.BERLIN
LAG = {"A75": 25, "A65": 35, "A11": 25}      # minutes from the end of a quarter hour to its publication
QH = timedelta(minutes=15)


def ts(values, start, end, head=""):
    points = "".join(f"<Point><position>{i + 1}</position><quantity>{v}</quantity></Point>" for i, v in enumerate(values) if v is not None)
    return (f"<TimeSeries>{head}<curveType>A01</curveType><Period><timeInterval><start>{start:%Y-%m-%dT%H:%MZ}</start>"
            f"<end>{end:%Y-%m-%dT%H:%MZ}</end></timeInterval><resolution>PT15M</resolution>{points}</Period></TimeSeries>")


class NightCase(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()
        self.addCleanup(m.CACHE.clear)
        self.at = datetime(2026, 12, 17, 12, 0, tzinfo=BERLIN)
        self.a40 = self.a18 = None                # MW per technology, None: not published
        self.down, self.calls = set(), []
        test = self

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.fromtimestamp(test.at.timestamp(), tz)

        for p in (patch.object(m, "entsoe_request", side_effect=self.upstream), patch.object(m, "GAPFILL", False), patch.object(m, "datetime", Clock),
                  patch.object(m.time, "time", side_effect=lambda: test.at.timestamp()), patch.object(m, "FORECASTS", ForecastHistory())):
            p.start()
            self.addCleanup(p.stop)

    def upstream(self, params, start, end):
        doc, kind = params["documentType"], params.get("processType") or params.get("contract_MarketAgreement.Type")
        self.calls.append((f"{doc}/{kind}" if kind else doc, start, end))
        if kind in self.down:
            raise RuntimeError("ENTSO-E API: connectTimeout")
        grid = [start + i * QH for i in range((end - start) // QH)]
        tomorrow_known = self.at.astimezone(BERLIN).hour >= 19
        last = (self.at.astimezone(BERLIN).date() + timedelta(days=tomorrow_known))

        def day_ahead(t, v):
            return v if t.astimezone(BERLIN).date() <= last else None
        if doc in LAG and kind != "A01":
            level = {"A75": 90, "A65": 50000, "A11": 700}[doc]
            values = [level + (t.astimezone(BERLIN).hour == 23) * 10 if t + QH + timedelta(minutes=LAG[doc]) <= self.at else None for t in grid]
        elif kind == "A01":
            values = [day_ahead(t, {"A69": 100, "A65": 51000, "A09": 500}[doc]) for t in grid]
        elif doc == "A09":
            values = [day_ahead(t, 600) for t in grid]
        else:
            mw = {"A40": self.a40, "A18": self.a18}[kind]
            values = [day_ahead(t, mw) if mw is not None else None for t in grid]
        if not any(v is not None for v in values):
            raise LookupError("No matching data found")
        if doc in ("A69", "A75"):
            body = "".join(ts(values, start, end, f"<MktPSRType><psrType>{p}</psrType></MktPSRType>") for p in ("B16", "B18", "B19"))
        else:
            body = ts(values, start, end)
        return f'<GL_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-6:generationloaddocument:3:0">{body}</GL_MarketDocument>'.encode()

    def clock(self, day, hour, minute):
        self.at = datetime(2026, 12, day, hour, minute, tzinfo=BERLIN)

    def first(self, panel, name):
        return datetime.fromisoformat(panel["series"][name][0]["t"]).astimezone(BERLIN).strftime("%d. %H:%M")


class TilesTests(NightCase):
    def test_tiles_run_on_over_midnight(self):
        self.clock(17, 0, 12)
        ren, load, flow = m.fetch_renewables(None, True), m.fetch_load(None, True), m.fetch_borders(None, ["FR", "AT"], True)
        # published by 00:12: renewables and flows up to 23:30, load up to 23:15
        self.assertEqual([datetime.fromisoformat(x).astimezone(BERLIN).strftime("%d. %H:%M") for x in
                          (ren["kpi"]["as_of"], load["kpi"]["as_of"], flow["kpi"]["as_of"])], ["16. 23:30", "16. 23:15", "16. 23:30"])
        self.assertEqual(ren["kpi"]["res_error_mw"], 0.0)              # 3 x (100 - 100)
        self.assertIsNotNone(ren["kpi"]["res_error_1h_mw"])
        self.assertEqual(ren["kpi"]["changes"]["d60_mw"], 30.0)        # 22:30: 3 x (90 - 100)
        self.assertTrue(all(r["physical"] is not None for r in flow["table"]))
        for name, panel in (("renewables", ren), ("load", load), ("borders", flow)):
            self.assertEqual(m.panel_quality(name, panel)["state"], "complete", name)
            self.assertFalse(m.staleness(name, panel)["stale"])
        self.assertIsNone(ren["kpi"]["day_avg_error_mw"])              # nothing of today yet
        self.assertIsNone(load["kpi"]["day_avg_surprise_mw"])

    def test_day_figures_start_at_midnight(self):
        self.clock(17, 2, 0)
        ren = m.fetch_renewables(None, True)
        self.assertEqual(ren["kpi"]["day_avg_error_mw"], -30.0)        # without 23:00-24:00, which was at 0

    def test_charts_show_the_evening_until_six(self):
        for hour, minute, start in ((0, 5, "16. 18:00"), (5, 55, "16. 18:00"), (6, 5, "17. 00:00"), (23, 40, "17. 00:00")):
            self.clock(17, hour, minute)
            for panel, name in ((m.fetch_renewables(None, True), "RES Day-ahead"), (m.fetch_load(None, True), "Load Forecast"),
                                (m.fetch_borders(None, ["FR", "AT"], True), "Net DA Schedule")):
                self.assertEqual((self.first(panel, name), panel["date"]), (start, "2026-12-17"))
                self.assertEqual(datetime.fromisoformat(panel["from"]).strftime("%d. %H:%M"), start)

    def test_other_days_stay_whole_days(self):
        self.clock(17, 0, 12)
        self.assertEqual(self.first(m.fetch_renewables("2026-12-15", True), "RES Day-ahead"), "15. 00:00")
        self.clock(17, 20, 0)
        tomorrow = m.fetch_renewables("2026-12-18", True)
        self.assertEqual((self.first(tomorrow, "RES Day-ahead"), tomorrow["kpi"]["as_of"]), ("18. 00:00", None))

    def test_yesterday_is_not_settled_during_the_night(self):
        yesterday = date(2026, 12, 16)
        for hour, ttl in ((0, 60), (5, 60), (7, m.PAST_DAY_CACHE_SECONDS)):
            self.clock(17, hour, 10)
            self.assertEqual(m.ttl_for(yesterday, 60), ttl)
        self.assertEqual(m.ttl_for(date(2026, 12, 15), 60), m.PAST_DAY_CACHE_SECONDS)


class RevisionTests(NightCase):
    def test_new_intraday_forecast_shows_as_a_revision(self):
        self.clock(17, 7, 0)
        self.assertIsNone(m.fetch_renewables(None, True)["kpi"]["next4h_revision_avg_mw"])   # nothing newer than day-ahead
        self.clock(17, 7, 50)
        m.fetch_renewables(None, True)
        self.a40 = 130
        self.clock(17, 8, 5)
        k = m.fetch_renewables(None, True)["kpi"]
        self.assertEqual((k["next4h_revision_avg_mw"], k["next4h_change_mw"], k["next4h_points"]), (90.0, 90.0, 16))
        self.assertEqual(datetime.fromisoformat(k["next4h_change_since"]).strftime("%H:%M"), "07:00")

    def test_next_four_hours_run_on_over_midnight(self):
        self.a18 = 120
        self.clock(16, 21, 40)
        m.fetch_renewables(None, True)
        self.a18 = 140
        for day, hour, minute, until in ((16, 22, 50, "03:00"), (17, 0, 1, "04:15")):
            self.clock(day, hour, minute)
            k = m.fetch_renewables(None, True)["kpi"]
            self.assertEqual((k["next4h_points"], k["next4h_revision_avg_mw"]), (16, 120.0))
            self.assertEqual(datetime.fromisoformat(k["next4h_window_end"]).astimezone(BERLIN).strftime("%H:%M"), until)
            if day == 16:
                self.assertEqual(k["next4h_change_mw"], 60.0)

    def test_intraday_forecast_is_asked_every_time_until_eleven(self):
        self.a40 = 130
        count = lambda kind: sum(c[0] == f"A69/{kind}" for c in self.calls)
        for minute in (5, 6, 7):
            self.clock(17, 8, minute)
            m.fetch_renewables(None, True)
        self.assertEqual((count("A40"), count("A01")), (3, 1))
        self.calls.clear()
        for minute in (5, 6):
            self.clock(17, 11, minute)
            m.fetch_renewables(None, True)
        self.assertEqual(count("A40"), 1)

    def test_a_failed_request_is_not_a_revision(self):
        self.a40, self.a18 = 130, 140
        self.down.add("A18")                       # e.g. right after a restart
        self.clock(17, 12, 0)
        with self.assertLogs("de_power_desk"):
            m.fetch_renewables(None, True)
        self.assertEqual(m.FORECASTS.versions, [])
        self.down.clear()
        self.clock(17, 12, 1)
        m.fetch_renewables(None, True)
        self.clock(17, 13, 20)
        self.assertEqual(m.fetch_renewables(None, True)["kpi"]["next4h_change_mw"], 0.0)

    def test_other_days_have_none(self):
        self.a18 = 140
        self.assertIsNone(m.fetch_renewables("2026-12-16", True)["kpi"]["next4h_revision_avg_mw"])


class RefresherTests(NightCase):
    def test_next_day_is_ready_at_midnight(self):
        r = m.BackgroundRefresher()
        r.SCHEDULE = tuple((n, e) for n, e in m.BackgroundRefresher.SCHEDULE if n in ("renewables", "load"))
        key = lambda name: r.key_of(name, date(2026, 12, 17))
        self.clock(16, 23, 40)
        r.run_once(now=1000.0)
        self.assertIsNone(m.CACHE.get_stale(key("renewables"), 3600))
        self.clock(16, 23, 46)
        r.run_once(now=1360.0)
        panels = {n: m.CACHE.get_stale(key(n), 3600) for n in ("renewables", "load")}
        self.assertEqual({p["date"] for p in panels.values()}, {"2026-12-17"})
        self.assertEqual(self.first(panels["renewables"], "RES Actual"), "16. 18:00")
        self.calls.clear()
        self.clock(16, 23, 47)
        r.run_once(now=1420.0)
        self.assertNotIn(m.day_bounds("2026-12-17")[1], {c[2] for c in self.calls if c[0] == "A75/A16"})   # not every minute
        self.clock(16, 23, 57)
        r.run_once(now=2020.0)
        self.assertIn(m.day_bounds("2026-12-17")[1], {c[2] for c in self.calls if c[0] == "A75/A16"})      # but once more at the end


class BalancingTests(NightCase):
    def test_balance_and_prices_reach_back(self):
        self.clock(17, 0, 20)
        midnight, end, d = m.day_bounds(None)
        start = m.window_start(d)
        n = int((self.at - start) / QH)
        block = {"status": {"nrv": "ok"}, "nrv": {start + i * QH: 100.0 for i in range(n)}, "aep": {start + i * QH: 50.0 for i in range(n)},
                 "afrr_up": {}, "afrr_down": {}, "mfrr_up": {}, "mfrr_down": {}}
        prices = lambda d, a, b, fetch=True: ({a + i * QH: 80.0 for i in range(int((b - a) / QH))}, "ok")
        with patch.object(m, "day_ahead_prices", side_effect=prices):
            p = m.with_day_ahead(m.build_balancing_ntp(d, midnight, end, block), d, midnight, end)
        self.assertEqual((self.first(p, "System balance MW"), self.first(p, "Day-ahead price")), ("16. 18:00", "16. 18:00"))
        self.assertEqual((p["kpi"]["system_now_mw"], p["kpi"]["imbalance_1h_avg_mw"]), (-100.0, -100.0))
        self.assertEqual(p["kpi"]["rebap_minus_da_eur_mwh"], -30.0)
        self.assertEqual(p["kpi"]["day_avg_price_eur_mwh"], 50.0)      # the one quarter hour of today


class PageTests(unittest.TestCase):
    def test_page_draws_the_evening(self):
        js = Path("app/static/app.js").read_text(encoding="utf-8")
        for needle in ("owner?.from", "sinceMidnight(d, err)", "revSince: ['Seit', 'Since']"):
            self.assertIn(needle, js)


if __name__ == "__main__":
    unittest.main()
