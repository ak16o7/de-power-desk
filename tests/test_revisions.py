"""Forecast revision tile: newest forecast against day-ahead and against an hour ago."""
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from app import main as m
from app.revisions import ForecastHistory

T = datetime(2026, 12, 17, 12, 0, tzinfo=m.UTC)
MIN = timedelta(minutes=1)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.h = ForecastHistory()

    def test_gives_the_state_at_a_time(self):
        for minute, mw in ((0, 500.0), (20, 600.0), (50, 650.0)):
            self.h.add(T + minute * MIN, {T: mw})
        self.assertIsNone(self.h.at(T - MIN))                       # the desk was not watching yet
        self.assertEqual([self.h.at(T + x * MIN)[T] for x in (0, 19, 20, 60)], [500.0, 500.0, 600.0, 650.0])

    def test_keeps_only_what_the_last_hour_needs(self):
        for minute in range(0, 600, 5):
            self.h.add(T + minute * MIN, {T: float(minute)})
        self.assertLessEqual(len(self.h.versions), 17)
        self.assertEqual(self.h.at(T + 530 * MIN)[T], 530.0)

    def test_same_forecast_is_no_new_version(self):
        self.h.add(T, {T: 1.0})
        self.h.add(T + MIN, {T: 1.0})
        self.h.add(T + MIN, {})
        self.assertEqual(self.h.versions, [(T, {T: 1.0})])


class PageTests(unittest.TestCase):
    def test_no_trading_signals(self):
        for f in ("app/static/app.js", "app/templates/index.html"):
            text = Path(f).read_text(encoding="utf-8")
            for gone in ("bullish", "bearish", "Intraday 08:00"):
                self.assertNotIn(gone, text)


if __name__ == "__main__":
    unittest.main()
