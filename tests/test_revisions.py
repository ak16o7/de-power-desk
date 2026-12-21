"""Forecast revisions (v5.12): newest forecast against earlier quarter hours and day-ahead."""
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from app import main as m
from app.revisions import ForecastHistory

UTC, BERLIN = m.UTC, m.BERLIN
T = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
MIN = timedelta(minutes=1)


def fc(mw):
    return {"RES": {T: float(mw)}}


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.h = ForecastHistory()

    def row(self, at, name):
        return self.h.table(at, [T], self.h.versions[-1][1], fc(1000))["values"]["RES"][name][0]

    def test_compares_with_the_state_at_the_start_of_the_quarter_hour(self):
        t0 = T.replace(hour=10)
        for minute, mw in ((0, 500), (20, 600), (50, 650), (62, 700), (74, 800)):
            self.h.add(T.date(), t0 + minute * MIN, fc(mw))
        at = t0 + 77 * MIN                                    # 11:17 -> 11:00, 10:45, 10:15
        table = self.h.table(at, [T], self.h.versions[-1][1], fc(1000))
        self.assertEqual(table["as_of"], (t0 + 75 * MIN).isoformat())
        self.assertEqual([self.row(at, x) for x in ("15", "30", "60", "da")], [150.0, 200.0, 300.0, -200.0])
        self.assertEqual(self.row(t0 + 89 * MIN, "15"), 150.0)   # same until the next quarter hour ...
        self.assertEqual(self.row(t0 + 90 * MIN, "15"), 0.0)     # ... then against 11:15

    def test_unknown_before_the_desk_was_watching(self):
        self.h.add(T.date(), T + 2 * MIN, fc(500))            # first look at 12:02, so 12:15 is the first one known
        table = self.h.table(T + 5 * MIN, [T], self.h.versions[-1][1], fc(1000))
        self.assertEqual(table["since"], (T + 15 * MIN).isoformat())
        self.assertIsNone(self.row(T + 29 * MIN, "15"))
        self.assertEqual(self.row(T + 30 * MIN, "15"), 0.0)
        self.assertIsNone(self.row(T + 30 * MIN, "30"))

    def test_keeps_only_what_is_needed(self):
        for minute in range(0, 600, 5):
            self.h.add(T.date(), T + minute * MIN, fc(minute))
        self.assertLessEqual(len(self.h.versions), 17)
        self.assertEqual(self.row(T + 599 * MIN, "60"), 595.0 - 525.0)

    def test_same_forecast_is_no_new_version_and_a_new_day_starts_over(self):
        self.h.add(date(2026, 12, 17), T, fc(1))
        self.h.add(date(2026, 12, 17), T + MIN, fc(1))
        self.assertEqual(len(self.h.versions), 1)
        self.h.add(date(2026, 12, 18), T + 2 * MIN, fc(1))
        self.assertEqual(self.h.versions, [(T + 2 * MIN, fc(1))])


def doc(start, end, mw):
    n = int((end - start).total_seconds() // 900)
    points = "".join(f"<Point><position>{i + 1}</position><quantity>{mw}</quantity></Point>" for i in range(n))
    ts = "".join(f"<TimeSeries><MktPSRType><psrType>{p}</psrType></MktPSRType><curveType>A01</curveType><Period><timeInterval>"
                 f"<start>{start:%Y-%m-%dT%H:%MZ}</start><end>{end:%Y-%m-%dT%H:%MZ}</end></timeInterval><resolution>PT15M</resolution>{points}</Period></TimeSeries>"
                 for p in ("B16", "B18", "B19"))
    return f'<GL_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-6:generationloaddocument:3:0">{ts}</GL_MarketDocument>'.encode()


class PanelTests(unittest.TestCase):
    """fetch_renewables on a clock that stands at a given time of 17 Dec 2026."""
    def setUp(self):
        m.CACHE.clear()
        self.addCleanup(m.CACHE.clear)
        self.mw = {"A01": 100, "A40": None, "A18": None, "A16": 90}   # None: not published yet
        self.down, self.calls = set(), []
        test = self

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.fromtimestamp(test.at.timestamp(), tz)

        def upstream(params, start, end):
            kind = params["processType"]
            test.calls.append(kind)
            if kind in test.down:
                raise RuntimeError("ENTSO-E API: connectTimeout")
            if test.mw[kind] is None:
                raise LookupError("No matching data found")
            return doc(start, end, test.mw[kind])
        for p in (patch.object(m, "entsoe_request", side_effect=upstream), patch.object(m, "GAPFILL", False), patch.object(m, "datetime", Clock),
                  patch.object(m.time, "time", side_effect=lambda: test.at.timestamp()), patch.object(m, "FORECASTS", ForecastHistory())):
            p.start()
            self.addCleanup(p.stop)

    def panel(self, hour, minute):
        self.at = datetime(2026, 12, 17, hour, minute, tzinfo=BERLIN)
        return m.fetch_renewables(None, True)

    def test_new_intraday_forecast_shows_as_a_revision(self):
        self.assertFalse(self.panel(7, 0)["revisions"]["newer"])
        self.panel(7, 50)
        self.mw["A40"] = 130
        p = self.panel(8, 5)
        r = p["revisions"]
        self.assertTrue(r["newer"])
        self.assertEqual(len(r["times"]), 16)
        self.assertEqual(datetime.fromisoformat(r["times"][0]).astimezone(BERLIN).strftime("%H:%M"), "08:15")
        self.assertEqual({k: v[0] for k, v in r["values"]["RES"].items()}, {"15": 90.0, "30": 90.0, "60": 90.0, "da": 90.0})
        self.assertEqual(r["values"]["Solar"]["15"][0], 30.0)
        self.assertEqual(p["kpi"]["next4h_revision_avg_mw"], 90.0)

    def test_intraday_forecast_is_asked_every_time_until_eleven(self):
        self.mw["A40"] = 130
        for minute in (5, 6, 7):
            self.panel(8, minute)
        self.assertEqual((self.calls.count("A40"), self.calls.count("A01")), (3, 1))
        self.calls.clear()
        self.panel(11, 5), self.panel(11, 6)
        self.assertEqual(self.calls.count("A40"), 1)

    def test_a_failed_request_is_not_a_revision(self):
        self.mw.update(A40=130, A18=140)
        self.down.add("A18")                       # e.g. right after a restart
        with self.assertLogs("de_power_desk"):
            self.panel(12, 0)
        self.assertEqual(m.FORECASTS.versions, [])
        self.down.clear()
        self.panel(12, 1)
        self.assertEqual(set(self.panel(12, 31)["revisions"]["values"]["RES"]["15"]), {0.0})

    def test_other_days_have_none(self):
        self.at = datetime(2026, 12, 17, 12, 0, tzinfo=BERLIN)
        self.assertNotIn("revisions", m.fetch_renewables("2026-12-16", True))

    def test_last_quarter_hour_of_the_day(self):
        self.mw["A18"] = 140
        self.assertEqual(self.panel(23, 50)["revisions"]["times"], [])


class PageTests(unittest.TestCase):
    def test_cells_instead_of_badges(self):
        js = Path("app/static/app.js").read_text(encoding="utf-8")
        html = Path("app/templates/index.html").read_text(encoding="utf-8")
        self.assertIn('id="revHeat"', html)
        self.assertIn("revTitle: ['Prognose jetzt gegenüber …', 'Forecast now vs. …']", js)
        for gone in ("bullish", "bearish", "Intraday 08:00"):
            self.assertNotIn(gone, js)
            self.assertNotIn(gone, html)


if __name__ == "__main__":
    unittest.main()
