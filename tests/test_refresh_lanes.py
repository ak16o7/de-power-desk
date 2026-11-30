"""Background refresher lanes and the split balancing panel (v5.8.7).

Measured 30.11.2026: a full refresh cycle took 4-6 min of ENTSO-E answers but
under 1 s of CPU, and the minute-fresh netztransparenz data queued behind it.
"""
import threading
import time
import unittest
from datetime import datetime
from unittest.mock import patch

from app import main as m

BERLIN = m.BERLIN


class LaneTests(unittest.TestCase):
    def test_every_job_is_in_exactly_one_lane(self):
        names = [n for n, _ in m.BackgroundRefresher.SCHEDULE]
        in_lanes = [n for jobs in m.BackgroundRefresher.LANES.values() for n in jobs]
        self.assertEqual(sorted(names), sorted(in_lanes))
        self.assertEqual(len(in_lanes), len(set(in_lanes)))
        self.assertEqual(set(m.BackgroundRefresher().jobs()), set(names))

    def test_netztransparenz_has_a_lane_of_its_own(self):
        lanes, every = m.BackgroundRefresher.LANES, dict(m.BackgroundRefresher.SCHEDULE)
        self.assertEqual(lanes['ntp'], ('balancing_ntp',))   # never waits for ENTSO-E
        self.assertEqual(lanes['fast'], ('renewables', 'load'))  # renewables before load
        self.assertEqual(every['balancing_ntp'], 60)
        self.assertLessEqual(every['renewables'], 120)
        self.assertIn('borders', lanes['slow'])

    def test_run_once_by_lane(self):
        r = m.BackgroundRefresher()
        r.jobs = lambda: {n: (lambda: None) for n, _ in r.SCHEDULE}
        self.assertEqual(r.run_once(now=10.0, lane='ntp'), ['balancing_ntp'])
        self.assertEqual(r.run_once(now=10.0, lane='fast'), ['renewables', 'load'])
        self.assertEqual(r.run_once(now=10.0, lane='slow'), ['balancing', 'borders', 'outages'])

    def test_ntp_job_refreshes_the_balancing_panel_key(self):
        d = datetime.now(BERLIN).date()
        self.assertEqual(m.BackgroundRefresher.key_of('balancing_ntp', d), m.cache_key('balancing', d))

    def test_slow_entsoe_answers_do_not_hold_up_netztransparenz(self):
        r = m.BackgroundRefresher()
        r.SCHEDULE = tuple((n, 0) for n, _ in m.BackgroundRefresher.SCHEDULE)
        r.TICK_SECONDS = 0.01
        release, fast_runs = threading.Event(), []
        def jobs():
            j = {n: (lambda: None) for n, _ in r.SCHEDULE}
            j['borders'] = lambda: release.wait(5)       # slow lane stuck
            j['renewables'] = lambda: release.wait(5)    # fast lane stuck
            j['balancing_ntp'] = lambda: fast_runs.append(1)
            return j
        r.jobs = jobs
        r.start()
        try:
            deadline = time.time() + 3
            while len(fast_runs) < 5 and time.time() < deadline:
                time.sleep(0.01)
            self.assertGreaterEqual(len(fast_runs), 5)   # while borders and renewables are still stuck
            self.assertNotIn('borders', r.last_ok)
            self.assertNotIn('renewables', r.last_ok)
        finally:
            release.set()
            r.stop()
        self.assertFalse(r.running)


def ntp_part(nrv_value):
    t = datetime(2026, 11, 30, 21, 30, tzinfo=BERLIN)
    # Shape of ntp.fetch_block: series {datetime: float}; rz is {area column: series}.
    return {'status': {'nrv': 'ok'}, 'diag': {'ms': time.time()}, 'nrv': {t: nrv_value}, 'afrr_up': {}, 'afrr_down': {},
            'mfrr_up': {}, 'mfrr_down': {}, 'rz': {'50Hertz': {t: 1.0}, 'Amprion': {}}, 'rz_status': 'ok', 'aep': {t: 291.38}, 'aep_status': 'ok'}


class RefreshBalancingTests(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()
        m.BALANCING_PARTS.clear()
        self.d = datetime.now(BERLIN).date()
        self.key = m.cache_key('balancing', self.d)
        self.entsoe, self.ntp = {'v': 'e1'}, ntp_part(-310.0)
        self.patches = [
            patch.object(m.ntp, 'configured', return_value=True),
            patch.object(m, '_balancing_entsoe', side_effect=lambda s, e: self.entsoe),
            patch.object(m, '_balancing_ntp', side_effect=lambda s, e: self.ntp),
            patch.object(m, 'build_balancing', side_effect=lambda d, s, e, parts, nd: {'updated': time.time(), 'entsoe': parts, 'ntp': nd}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def panel(self):
        return m.CACHE.get_stale(self.key, 3600)

    def test_fast_lane_waits_for_the_first_entsoe_part(self):
        self.assertFalse(m.refresh_balancing(full=False))
        self.assertIsNone(self.panel())

    def test_full_then_fast_only_rebuilds_when_netztransparenz_changed(self):
        self.assertTrue(m.refresh_balancing(full=True))
        self.assertEqual(self.panel()['entsoe'], {'v': 'e1'})
        built = self.panel()['updated']
        self.ntp = ntp_part(-310.0)            # same values, new diag timings
        self.assertFalse(m.refresh_balancing(full=False))
        self.assertEqual(self.panel()['updated'], built)
        self.ntp = ntp_part(-120.0)            # a new NRV value
        self.assertTrue(m.refresh_balancing(full=False))
        self.assertEqual(self.panel()['ntp']['nrv'], ntp_part(-120.0)['nrv'])
        self.assertEqual(self.panel()['entsoe'], {'v': 'e1'})   # last ENTSO-E part reused

    def test_a_full_run_does_not_roll_back_newer_netztransparenz_data(self):
        m.refresh_balancing(full=True)
        newer = ntp_part(-50.0)
        with m.BALANCING_LOCK:   # the fast lane finished after the slow lane's netztransparenz call
            m.BALANCING_PARTS[self.d.isoformat()].update(ntp=newer, ntp_at=time.monotonic() + 3600)
        self.entsoe, self.ntp = {'v': 'e2'}, ntp_part(-310.0)
        self.assertTrue(m.refresh_balancing(full=True))
        self.assertEqual(self.panel()['entsoe'], {'v': 'e2'})
        self.assertEqual(self.panel()['ntp']['nrv'], newer['nrv'])

    def test_netztransparenz_failure_in_a_full_run_still_rebuilds_with_entsoe(self):
        m.refresh_balancing(full=True)
        self.entsoe = {'v': 'e3'}
        with patch.object(m, '_balancing_ntp', side_effect=RuntimeError('ntp down')), self.assertLogs('de_power_desk', level='WARNING'):
            self.assertTrue(m.refresh_balancing(full=True))
        self.assertEqual(self.panel()['entsoe'], {'v': 'e3'})
        self.assertEqual(self.panel()['ntp']['nrv'], ntp_part(-310.0)['nrv'])   # previous part kept

    def test_fingerprint_follows_values_not_timings(self):
        a, b = ntp_part(-310.0), ntp_part(-310.0)
        b['diag'] = {'other': 1}
        self.assertEqual(m._ntp_fingerprint(a), m._ntp_fingerprint(b))
        b['rz']['Amprion'] = {datetime(2026, 11, 30, 21, 45, tzinfo=BERLIN): 5.0}
        self.assertNotEqual(m._ntp_fingerprint(a), m._ntp_fingerprint(b))
        self.assertIsNone(m._ntp_fingerprint(None))

    def test_without_netztransparenz_the_fast_job_does_nothing(self):
        with patch.object(m.ntp, 'configured', return_value=False):
            self.assertFalse(m.refresh_balancing(full=False))

    def test_parts_of_previous_days_are_dropped(self):
        m.BALANCING_PARTS['2020-01-01'] = {'entsoe': {}}
        m.refresh_balancing(full=True)
        self.assertEqual(list(m.BALANCING_PARTS), [self.d.isoformat()])

    def test_visitor_path_still_fetches_both_parts(self):
        out = m.fetch_balancing(None, force=True)
        self.assertEqual(out['entsoe'], {'v': 'e1'})
        self.assertEqual(out['ntp']['nrv'], self.ntp['nrv'])


if __name__ == '__main__':
    unittest.main()
