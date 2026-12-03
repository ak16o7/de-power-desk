"""Live box: minute NRV of the running quarter-hour and the direction of the next tradable one."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app import main as m, ntp

UTC = timezone.utc
MIN = timedelta(minutes=1)


def minutes_until(end, value, n=60):
    """n published minutes ending at `end`, all with `value` (DEADBAND allowed)."""
    return {end - (j + 1) * MIN: value for j in range(n)}


class ParseTests(unittest.TestCase):
    def test_values_deadband_and_missing(self):
        text = ("Datum;Zeitzone;von;bis;Datenkategorie;Datentyp;Einheit;Deutschland;Status\n"
                "03.12.2026;UTC;17:00;17:01;NRV-Saldo minütlich;Betrieblich;MW;-;1\n"
                "03.12.2026;UTC;17:01;17:02;NRV-Saldo minütlich;Betrieblich;MW;700,000;1\n"
                "03.12.2026;UTC;17:02;17:03;NRV-Saldo minütlich;Betrieblich;MW;-1.234,500;1\n"
                "03.12.2026;UTC;17:03;17:04;NRV-Saldo minütlich;Betrieblich;MW;N.A.;1\n")
        got = ntp.parse_minutes(text)
        t = datetime(2026, 12, 3, 17, 0, tzinfo=UTC)
        self.assertEqual([got[t + j * MIN] for j in range(4)], [ntp.DEADBAND, 700.0, -1234.5, None])

    def test_changed_layout_is_an_error_not_silence(self):
        with self.assertRaises(RuntimeError):
            ntp.parse_minutes("Datum;Zeitzone;von;bis;Wert\n03.12.2026;UTC;17:00;17:01;5\n")


class DirectionTests(unittest.TestCase):
    T = datetime(2026, 12, 3, 17, 45, tzinfo=UTC)

    def test_a_clearly_short_system_signals_short(self):
        r = m.nrv_direction(minutes_until(self.T - 7 * MIN, 1200.0), self.T - 7 * MIN, self.T)
        self.assertEqual((r["k"], r["signal"]), (7, "short"))
        self.assertGreater(r["p_short"], 0.75)

    def test_a_clearly_long_system_signals_long(self):
        r = m.nrv_direction(minutes_until(self.T - 7 * MIN, -1200.0), self.T - 7 * MIN, self.T)
        self.assertEqual(r["signal"], "long")
        self.assertLess(r["p_short"], 0.25)

    def test_a_calm_system_says_nothing(self):
        r = m.nrv_direction(minutes_until(self.T - 7 * MIN, ntp.DEADBAND), self.T - 7 * MIN, self.T)
        self.assertIsNone(r["signal"])
        self.assertTrue(0.25 < r["p_short"] < 0.75)

    def test_too_early_or_with_gaps_no_forecast(self):
        self.assertEqual(m.nrv_direction(minutes_until(self.T - 30 * MIN, 1200.0), self.T - 30 * MIN, self.T)["reason"], "early")
        holes = minutes_until(self.T - 7 * MIN, 1200.0)
        holes[self.T - 9 * MIN] = None
        self.assertEqual(m.nrv_direction(holes, self.T - 7 * MIN, self.T)["reason"], "gaps")

    def test_features_match_the_fit(self):
        # 10 minutes: newest 900, then 600, then deadband; quarter-hour :45 -> dummy 3
        mins = {self.T - 7 * MIN - (j + 1) * MIN: v for j, v in enumerate([900.0, 600.0] + [ntp.DEADBAND] * 8)}
        x = m.nrv_features(mins, self.T - 7 * MIN, self.T)
        self.assertEqual(x[:8], [1.0, 1.8, 1.0, 0.3, 2.0, 0.0, 0.0, 1.0])


class LiveTests(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()

    def test_cells_and_next_quarter_hours(self):
        now = datetime(2026, 12, 3, 17, 51, 30, tzinfo=UTC)          # 18:51:30 Berlin
        newest_end = datetime(2026, 12, 3, 17, 49, tzinfo=UTC)       # published up to 18:49
        mins = minutes_until(newest_end, ntp.DEADBAND)
        mins[newest_end - MIN] = 800.0
        mins[newest_end - 2 * MIN] = -650.0
        mins[newest_end - 5 * MIN] = None                            # one missing minute
        with patch.object(m.ntp, 'configured', return_value=True):
            live = m.build_nrv_live(now, mins)
        self.assertEqual(live["status"], "ok")
        self.assertEqual(live["running_start"][11:16], "18:45")
        self.assertEqual(live["delay_s"], 150)
        states = [c["state"] for c in live["minutes"]]
        self.assertEqual(len(states), 30)                            # 18:30-18:59
        self.assertEqual(states[17:19], ["long", "short"])          # 18:47, 18:48
        self.assertEqual(states[14], "missing")                     # 18:44
        self.assertEqual(states[19:], ["pending"] * 11)             # 18:49 on
        nxt = live["next"]
        self.assertEqual([x["start"][11:16] for x in nxt], ["19:00", "19:15"])
        self.assertEqual([x["gate_closure"][11:16] for x in nxt], ["18:55", "19:10"])
        self.assertEqual([x["k"] for x in nxt], [11, 26])
        self.assertEqual(nxt[1]["reason"], "early")

    def test_without_credentials_nothing_is_fetched(self):
        with patch.object(m.ntp, 'configured', return_value=False), patch.object(m.ntp, 'fetch_minutes') as f:
            self.assertEqual(m.build_nrv_live()["status"], "disabled")
        f.assert_not_called()

    def test_upstream_error_is_reported(self):
        with patch.object(m.ntp, 'configured', return_value=True), \
                patch.object(m.ntp, 'fetch_minutes', side_effect=RuntimeError('HTTP 500')), self.assertLogs('de_power_desk', level='WARNING'):
            self.assertEqual(m.build_nrv_live()["status"], "error")

    def test_freshness_lists_the_live_box(self):
        m.CACHE.set(m.NRV_LIVE_KEY, {"updated": "2026-12-03T18:52:00+01:00"}, 60)
        self.assertEqual(m.api_freshness()["live"], "2026-12-03T18:52:00+01:00")


class TrackTests(unittest.TestCase):
    def test_counts_only_after_training_and_grades_signals(self):
        start = m.NRV_TRAINED_UNTIL
        now = start + timedelta(hours=2)
        mins, qh = {}, {}
        t = start - timedelta(minutes=30)
        while t < now:
            # first hour clearly short, second hour calm
            mins[t] = 1200.0 if t < start + timedelta(hours=1) else ntp.DEADBAND
            t += MIN
        t = start
        while t < now:
            qh[t] = 400.0 if t < start + timedelta(hours=1) else -300.0
            t += timedelta(minutes=15)
        r = m.nrv_track(now, mins, qh)
        self.assertEqual(r["quarter_hours"], 8)
        # 4 short quarter-hours called short; the first calm one is still called
        # short from the minutes before it (a miss), the later calm ones say nothing.
        self.assertEqual((r["signals"], r["hits"]), (5, 4))
        self.assertEqual(r["since"][:10], start.astimezone(m.BERLIN).date().isoformat())

    def test_nothing_before_the_training_end(self):
        self.assertIsNone(m.nrv_track(m.NRV_TRAINED_UNTIL - timedelta(days=1), {}, {}))


if __name__ == '__main__':
    unittest.main()
