"""Today's panels on a clock: one delivery day from 00:00 to 24:00, and nothing held back."""
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

from app import main as m

BERLIN, UTC = m.BERLIN, m.UTC


def doc(start, end, mw, until):
    n = int((min(end, until) - start).total_seconds() // 900)
    points = "".join(f"<Point><position>{i + 1}</position><quantity>{mw}</quantity></Point>" for i in range(n))
    ts = "".join(f"<TimeSeries><MktPSRType><psrType>{p}</psrType></MktPSRType><curveType>A01</curveType><Period><timeInterval>"
                 f"<start>{start:%Y-%m-%dT%H:%MZ}</start><end>{end:%Y-%m-%dT%H:%MZ}</end></timeInterval><resolution>PT15M</resolution>{points}</Period></TimeSeries>"
                 for p in ("B16", "B18", "B19"))
    return f'<GL_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-6:generationloaddocument:3:0">{ts}</GL_MarketDocument>'.encode()


class TodayTests(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()
        self.addCleanup(m.CACHE.clear)
        self.calls = []
        test = self

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.fromtimestamp(test.at.timestamp(), tz)

        def upstream(params, start, end):
            kind = params["processType"]
            test.calls.append((kind, start))
            until = test.at - timedelta(minutes=25) if kind == "A16" else end
            if kind == "A18" or until <= start:
                raise LookupError("No matching data found")
            return doc(start, end, 100, until)
        for p in (patch.object(m, "entsoe_request", side_effect=upstream), patch.object(m, "GAPFILL", False), patch.object(m, "datetime", Clock),
                  patch.object(m.time, "time", side_effect=lambda: test.at.timestamp())):
            p.start()
            self.addCleanup(p.stop)

    def renewables(self, hour, minute):
        self.at = datetime(2026, 12, 17, hour, minute, tzinfo=BERLIN)
        return m.fetch_renewables(None, True)

    def test_a_new_day_shows_nothing_of_the_day_before(self):
        midnight = m.day_bounds("2026-12-17")[0]
        self.assertIsNone(self.renewables(0, 5)["kpi"]["as_of"])      # nothing reported yet
        for hour, minute in ((0, 5), (1, 0), (23, 50)):
            panel = self.renewables(hour, minute)
            times = [datetime.fromisoformat(p["t"]) for points in panel["series"].values() for p in points]
            self.assertGreaterEqual(min(times), midnight)
            self.assertEqual({s for _, s in self.calls}, {midnight})

    def test_intraday_forecast_is_asked_every_time_until_eleven(self):
        count = lambda kind: sum(k == kind for k, _ in self.calls)
        for minute in (5, 6, 7):
            self.renewables(8, minute)
        self.assertEqual((count("A40"), count("A01")), (3, 1))
        self.calls.clear()
        self.renewables(11, 5), self.renewables(11, 6)
        self.assertEqual(count("A40"), 1)

    def test_yesterday_is_not_settled_during_the_night(self):
        for hour, ttl in ((0, 60), (5, 60), (7, m.PAST_DAY_CACHE_SECONDS)):
            self.at = datetime(2026, 12, 17, hour, 10, tzinfo=BERLIN)
            self.assertEqual(m.ttl_for(date(2026, 12, 16), 60), ttl)
        self.assertEqual(m.ttl_for(date(2026, 12, 15), 60), m.PAST_DAY_CACHE_SECONDS)


if __name__ == "__main__":
    unittest.main()
