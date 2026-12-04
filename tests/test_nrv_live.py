"""Live box: minute NRV of the last hour and the NRV traffic light; the direction model (not shown) is still tested."""
import asyncio
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import PropertyMock, patch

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


class AmpelTests(unittest.TestCase):
    def test_parse(self):
        got = ntp.parse_traffic_light('[{"From": "2026-12-03T22:30:00Z", "To": "2026-12-03T22:31:00Z", "Value": "GREEN_POS"},'
                                      ' {"From": "2026-12-03T22:31:00Z", "To": "2026-12-03T22:32:00Z", "Value": "N.A."}]')
        self.assertEqual(got, {datetime(2026, 12, 3, 22, 30, tzinfo=UTC): "GREEN_POS", datetime(2026, 12, 3, 22, 31, tzinfo=UTC): "N.A."})
        with self.assertRaises(RuntimeError):
            ntp.parse_traffic_light('{"message": "changed"}')

    def test_states(self):
        self.assertEqual(m.ampel_state("BLUE"), {"level": "blue", "side": None, "value": "BLUE"})
        self.assertEqual(m.ampel_state("GREEN_POS")["side"], "short")    # deficit
        self.assertEqual(m.ampel_state("RED_NEG")["side"], "long")       # surplus
        self.assertEqual(m.ampel_state("YELLOW_POS")["level"], "yellow")
        self.assertIsNone(m.ampel_state("N.A."))
        self.assertIsNone(m.ampel_state(None))

    def test_newest_valid_value_and_since(self):
        t0 = datetime(2026, 12, 3, 22, 20, tzinfo=UTC)
        lights = {t0 + j * MIN: v for j, v in enumerate(["BLUE", "GREEN_POS", "GREEN_POS", "GREEN_POS", "N.A."])}
        a = m.live_ampel(lights, t0 + 5 * MIN + 30 * timedelta(seconds=1))
        self.assertEqual((a["level"], a["side"]), ("green", "short"))
        self.assertEqual(a["since"][11:16], "23:21")                     # Berlin
        self.assertFalse(a["since_open"])                                # BLUE before it
        self.assertTrue(m.live_ampel({t0: "BLUE", t0 + MIN: "BLUE"}, t0 + 2 * MIN)["since_open"])
        self.assertEqual(a["minute_end"][11:16], "23:24")
        self.assertEqual(a["delay_s"], 90)
        self.assertFalse(a["stale"])
        self.assertTrue(m.live_ampel(lights, t0 + 30 * MIN)["stale"])
        self.assertIsNone(m.live_ampel({t0: "N.A."}, t0))


class LiveTests(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()

    def test_hour_up_to_now_and_the_published_frontier(self):
        now = datetime(2026, 12, 3, 17, 51, 30, tzinfo=UTC)          # 18:51:30 Berlin
        newest_end = datetime(2026, 12, 3, 17, 49, tzinfo=UTC)       # published up to 18:49
        mins = minutes_until(newest_end, ntp.DEADBAND, n=90)
        mins[newest_end - MIN] = 800.0                               # 18:48 short
        mins[newest_end - 2 * MIN] = -650.0                          # 18:47 long
        mins[newest_end - 5 * MIN] = None                            # 18:44 missing
        mins[datetime(2026, 12, 3, 16, 50, tzinfo=UTC)] = 1500.0     # 17:50 Berlin: before the window
        with patch.object(m.ntp, 'configured', return_value=True):
            live = m.build_nrv_live(now, mins, {newest_end: "GREEN_POS"})
        self.assertEqual(live["status"], "ok")
        self.assertEqual(live["start"][11:16], "17:51")
        self.assertEqual((live["newest_minute_end"][11:16], live["delay_s"]), ("18:49", 150))
        cells = live["minutes"]
        self.assertEqual((len(cells), cells[0]["t"][11:16], cells[-1]["t"][11:16]), (61, "17:51", "18:51"))
        states = [c["state"] for c in cells]
        self.assertEqual(states[56:58], ["long", "short"])            # 18:47, 18:48
        self.assertEqual(states[-3:], ["pending"] * 3)                # 18:49, 18:50, running 18:51
        self.assertEqual((states[53], live["missing"]), ("missing", 1))
        self.assertNotIn("short", states[:56])
        self.assertEqual(live["ampel"]["side"], "short")

    def test_ampel_failure_keeps_the_minutes(self):
        now = datetime(2026, 12, 3, 17, 51, 30, tzinfo=UTC)
        with patch.object(m.ntp, 'configured', return_value=True), \
                patch.object(m.ntp, 'fetch_traffic_light', side_effect=RuntimeError('HTTP 500')), self.assertLogs('de_power_desk', level='WARNING'):
            live = m.build_nrv_live(now, minutes_until(now.replace(second=0) - MIN, ntp.DEADBAND))
        self.assertEqual((live["status"], live["ampel"]), ("ok", None))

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


class LiveRefreshTests(unittest.TestCase):
    """The live lane runs every second but asks netztransparenz only when something is due."""
    def setUp(self):
        m.CACHE.clear()
        m._LIVE_RAW.update({"minutes": None, "lights": None, "m_at": -1e9, "a_at": -1e9, "error": None})

    def run_at(self, now, mono, published_until):
        mins = minutes_until(published_until, ntp.DEADBAND, n=70)
        lights = {published_until - MIN: "BLUE"}
        with patch.object(m.ntp, 'configured', return_value=True), \
                patch.object(m.ntp, 'fetch_minutes', return_value=mins) as fm, \
                patch.object(m.ntp, 'fetch_traffic_light', return_value=lights) as fa:
            changed = m.refresh_nrv_live(now, mono)
        return fm.call_count, fa.call_count, changed

    def test_fetches_only_when_the_next_minute_is_due(self):
        t0 = datetime(2026, 12, 4, 1, 30, 0, tzinfo=UTC)
        pub = datetime(2026, 12, 4, 1, 28, tzinfo=UTC)              # minute 01:27 is the newest (ends 01:28)
        at = lambda s, until=pub: self.run_at(t0 + timedelta(seconds=s), float(s), until)
        self.assertEqual(at(0), (1, 1, True))                       # first call: both
        self.assertEqual(at(1)[:2], (0, 0))
        self.assertEqual(at(20)[:2], (0, 0))                        # 01:28 not due before 01:29 + 110 s = 01:30:50
        self.assertEqual(at(31)[:2], (1, 1))                        # 30 s since the last call: both
        self.assertEqual(at(51)[:2], (1, 0))                        # due: minutes every 5 s
        self.assertEqual(at(53)[:2], (0, 0))                        # not within 5 s
        new = pub + MIN
        self.assertEqual(at(56, new)[:2], (1, 0))                   # 01:28 arrives
        self.assertEqual(at(57, new)[:2], (0, 1))                   # the Ampel is behind it: fetch it now
        self.assertEqual(at(62, new)[:2], (0, 0))                   # all there, next minute due 01:31:50

    def test_an_upstream_stall_slows_down_to_every_30_seconds(self):
        t0 = datetime(2026, 12, 4, 1, 30, 0, tzinfo=UTC)
        old = datetime(2026, 12, 4, 1, 20, tzinfo=UTC)              # ten minutes behind
        self.assertEqual(self.run_at(t0, 0.0, old)[:2], (1, 1))
        calls = [self.run_at(t0 + timedelta(seconds=s), float(s), old)[0] for s in range(1, 61)]
        self.assertEqual(sum(calls), 2)                             # at 30 s and 60 s only

    def test_upstream_error_keeps_the_last_minutes(self):
        t0 = datetime(2026, 12, 4, 1, 30, 0, tzinfo=UTC)
        self.run_at(t0, 0.0, datetime(2026, 12, 4, 1, 28, tzinfo=UTC))
        with patch.object(m.ntp, 'configured', return_value=True), \
                patch.object(m.ntp, 'fetch_minutes', side_effect=RuntimeError('HTTP 503')), \
                patch.object(m.ntp, 'fetch_traffic_light', side_effect=RuntimeError('HTTP 503')), self.assertLogs('de_power_desk', level='WARNING'):
            m.refresh_nrv_live(t0 + timedelta(seconds=40), 40.0)
        live = m.CACHE.get(m.NRV_LIVE_KEY)
        self.assertEqual((live["status"], live["newest_minute_end"][11:16]), ("ok", "02:28"))
        self.assertEqual(live["ampel"]["level"], "blue")


class LongPollTests(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()
        self.payload = {"status": "ok", "newest_minute_end": "2026-12-04T02:28:00+01:00", "ampel": None}
        self.payload["mark"] = m.live_mark(self.payload)
        m.CACHE.set(m.NRV_LIVE_KEY, self.payload, 60)

    def call(self, after=None, running=True, wait=0.6):
        with patch.object(type(m.REFRESHER), 'running', new_callable=PropertyMock, return_value=running), \
                patch.object(m, 'LIVE_WAIT_SECONDS', wait):
            return asyncio.run(m.api_nrv_live(after))

    def test_without_a_mark_it_answers_at_once(self):
        self.assertEqual(self.call()["mark"], self.payload["mark"])

    def test_nothing_new_answers_204_after_the_wait(self):
        t = time.monotonic()
        r = self.call(self.payload["mark"])
        self.assertEqual(r.status_code, 204)
        self.assertGreaterEqual(time.monotonic() - t, 0.5)

    def test_new_data_during_the_wait_is_sent_right_away(self):
        new = {**self.payload, "newest_minute_end": "2026-12-04T02:29:00+01:00"}
        new["mark"] = m.live_mark(new)
        threading.Timer(0.2, lambda: m.CACHE.set(m.NRV_LIVE_KEY, new, 60)).start()
        t = time.monotonic()
        r = self.call(self.payload["mark"], wait=5)
        self.assertEqual(r["newest_minute_end"][11:16], "02:29")
        self.assertLess(time.monotonic() - t, 1.5)

    def test_without_the_refresher_it_never_waits(self):
        self.assertEqual(self.call(self.payload["mark"], running=False).status_code, 204)
        self.assertEqual(self.call("old", running=False)["mark"], self.payload["mark"])
