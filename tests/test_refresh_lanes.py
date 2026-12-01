"""Refresher lanes and the balancing panel from netztransparenz (v5.8.7, v5.8.8).

Measured 30.11.2026: a full refresh cycle took 4-6 min of ENTSO-E answers but
under 1 s of CPU, and the minute-fresh netztransparenz data queued behind it.
On 01.12.2026 the balancing panel moved to netztransparenz alone: ENTSO-E
A86/A85 carry the same figures later (A86 x 4 = -NRV-Saldo, A85 = AEP-Schätzer)
and the settled reBAP weeks after netztransparenz.
"""
import threading
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from app import main as m
from app.quality import panel_quality

BERLIN = m.BERLIN


class LaneTests(unittest.TestCase):
    def test_every_job_is_in_exactly_one_lane(self):
        names = [n for n, _ in m.BackgroundRefresher.SCHEDULE]
        in_lanes = [n for jobs in m.BackgroundRefresher.LANES.values() for n in jobs]
        self.assertEqual(sorted(names), sorted(in_lanes))
        self.assertEqual(len(in_lanes), len(set(in_lanes)))
        self.assertEqual(set(m.BackgroundRefresher().jobs()), set(names))

    def test_balancing_has_a_lane_of_its_own(self):
        lanes, every = m.BackgroundRefresher.LANES, dict(m.BackgroundRefresher.SCHEDULE)
        self.assertEqual(lanes['balancing'], ('balancing',))   # never waits for ENTSO-E
        self.assertEqual(lanes['fast'], ('renewables', 'load'))  # renewables before load
        self.assertIn(every['balancing'], (60, 180))           # 60 with netztransparenz, 180 without
        self.assertLessEqual(every['renewables'], 120)

    def test_run_once_by_lane(self):
        r = m.BackgroundRefresher()
        r.jobs = lambda: {n: (lambda: None) for n, _ in r.SCHEDULE}
        self.assertEqual(r.run_once(now=10.0, lane='balancing'), ['balancing'])
        self.assertEqual(r.run_once(now=10.0, lane='fast'), ['renewables', 'load'])
        self.assertEqual(r.run_once(now=10.0, lane='slow'), ['day_ahead', 'borders', 'outages'])  # DA prices first: one quick call

    def test_slow_entsoe_answers_do_not_hold_up_the_balancing_lane(self):
        r = m.BackgroundRefresher()
        r.SCHEDULE = tuple((n, 0) for n, _ in m.BackgroundRefresher.SCHEDULE)
        r.TICK_SECONDS = 0.01
        release, runs = threading.Event(), []
        def jobs():
            j = {n: (lambda: None) for n, _ in r.SCHEDULE}
            j['borders'] = lambda: release.wait(5)       # slow lane stuck
            j['renewables'] = lambda: release.wait(5)    # fast lane stuck
            j['balancing'] = lambda: runs.append(1)
            return j
        r.jobs = jobs
        r.start()
        try:
            deadline = time.time() + 3
            while len(runs) < 5 and time.time() < deadline:
                time.sleep(0.01)
            self.assertGreaterEqual(len(runs), 5)
            self.assertNotIn('borders', r.last_ok)
            self.assertNotIn('renewables', r.last_ok)
        finally:
            release.set()
            r.stop()
        self.assertFalse(r.running)


def block(nrv=-310.0, aep=291.38, rebap=None, quality='operational', extra_mtu=False):
    """Shape of ntp.fetch_block for one or two MTUs of 30.11.2026."""
    t = datetime(2026, 11, 30, 21, 30, tzinfo=BERLIN).astimezone(m.UTC)
    ts = [t, t + timedelta(minutes=15)] if extra_mtu else [t]
    return {'status': {'nrv': 'ok', 'afrr': 'ok', 'mfrr': 'ok'}, 'diag': {'ms': time.time()},
            'quality': {'nrv': quality, 'afrr': quality, 'mfrr': quality},
            'nrv': {x: nrv for x in ts}, 'afrr_up': {x: 0.0 for x in ts}, 'afrr_down': {x: 235.0 for x in ts},
            'mfrr_up': {x: 0.0 for x in ts}, 'mfrr_down': {x: 0.0 for x in ts},
            'rz': {}, 'rz_status': 'not_requested', 'aep': {x: aep for x in ts}, 'aep_status': 'ok',
            'rebap_short': dict(rebap or {}), 'rebap_long': dict(rebap or {}), 'rebap_status': 'ok' if rebap else 'not_requested'}


class NtpPanelTests(unittest.TestCase):
    d = datetime(2026, 11, 30).date()

    def build(self, nd):
        start, end, d = m.day_bounds(self.d.isoformat())
        return m.build_balancing_ntp(d, start, end, nd)

    def test_system_balance_is_minus_nrv_and_the_estimate_is_the_price(self):
        p = self.build(block())
        self.assertEqual(p['mode'], 'ntp')
        self.assertEqual([q['v'] for q in p['series']['System balance MW']], [310.0])   # NRV -310 = system long
        self.assertEqual(p['kpi']['system_now_state'], 'surplus')
        self.assertEqual(p['kpi']['nrv_state'], 'surplus')
        self.assertEqual(p['kpi']['imbalance_price_eur_mwh'], 291.38)
        self.assertEqual(p['kpi']['price_status'], 'preliminary')
        self.assertEqual(p['kpi']['imbalance_status'], 'preliminary')
        self.assertEqual(p['kpi']['afrr_de_mw'], -235.0)
        self.assertEqual(p['kpi']['price_source'], 'AEP-Schätzer (netztransparenz.de)')
        self.assertEqual(set(p['sources']), {'NTP'})   # no ENTSO-E documents
        self.assertEqual(panel_quality('balancing', p)['state'], 'complete')

    def test_settled_rebap_replaces_the_estimate(self):
        t = datetime(2026, 11, 30, 21, 30, tzinfo=BERLIN).astimezone(m.UTC)
        p = self.build(block(rebap={t: 512.0}, quality='final'))
        self.assertEqual(p['kpi']['imbalance_price_eur_mwh'], 512.0)
        self.assertEqual(p['kpi']['price_status'], 'final')
        self.assertEqual(p['kpi']['imbalance_status'], 'final')
        self.assertEqual(p['kpi']['price_source'], 'reBAP (settled, netztransparenz.de)')
        mixed = self.build(block(rebap={t: 512.0}, quality='mixed', extra_mtu=True))
        self.assertEqual(mixed['kpi']['price_status'], 'mixed')       # second MTU still the estimate
        self.assertEqual(mixed['kpi']['imbalance_status'], 'mixed')
        self.assertEqual([q['v'] for q in mixed['series']['Imbalance price']], [512.0, 291.38])

    def test_two_settled_prices_are_kept_apart(self):
        t = datetime(2026, 11, 30, 21, 30, tzinfo=BERLIN).astimezone(m.UTC)
        nd = block(rebap={t: 500.0})
        nd['rebap_long'] = {t: 480.0}
        p = self.build(nd)
        self.assertEqual(p['kpi']['price_mode'], 'dual')
        self.assertEqual(p['kpi']['imbalance_price_short_eur_mwh'], 500.0)
        self.assertEqual(p['kpi']['imbalance_price_long_eur_mwh'], 480.0)


class BalancingSourceTests(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()
        m.BALANCING_STATE.update(fp=None, day=None, fallback_at=None)
        self.nd = block()
        self.calls = {'ntp': [], 'entsoe': 0}
        def fetch_block(start, end, include_rz=False, quality_assured=False):
            self.calls['ntp'].append(quality_assured)
            return self.nd
        def entsoe(start, end):
            self.calls['entsoe'] += 1
            return {'v': 'entsoe'}
        self.patches = [patch.object(m.ntp, 'configured', return_value=True),
                        patch.object(m.ntp, 'fetch_block', side_effect=fetch_block),
                        patch.object(m, '_balancing_entsoe', side_effect=entsoe),
                        patch.object(m, 'build_balancing', side_effect=lambda d, s, e, parts, nd: {'updated': time.time(), 'mode': 'entsoe'})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def panel(self):
        d = datetime.now(BERLIN).date()
        return m.CACHE.get_stale(m.cache_key('balancing', d), 3600)

    def test_netztransparenz_alone_no_entsoe_calls(self):
        self.assertTrue(m.refresh_balancing())
        self.assertEqual(self.panel()['mode'], 'ntp')
        self.assertEqual(self.calls['entsoe'], 0)
        self.assertEqual(self.calls['ntp'], [False])       # today: nothing settled to ask for

    def test_unchanged_netztransparenz_data_is_not_stored_again(self):
        m.refresh_balancing()
        built = self.panel()['updated']
        self.nd = block()                                  # same values, new diag timings
        self.assertFalse(m.refresh_balancing())
        self.assertEqual(self.panel()['updated'], built)
        self.nd = block(nrv=-120.0)
        self.assertTrue(m.refresh_balancing())
        self.assertEqual(self.panel()['kpi']['system_now_mw'], 120.0)

    def test_without_nrv_entsoe_fallback_at_most_every_few_minutes(self):
        self.nd = {**block(), 'status': {'nrv': 'error', 'afrr': 'ok', 'mfrr': 'ok'}, 'nrv': {}}
        with self.assertLogs('de_power_desk', level='WARNING'):
            self.assertTrue(m.refresh_balancing())
        self.assertEqual(self.panel()['mode'], 'entsoe')
        self.assertFalse(m.refresh_balancing())            # a minute later: no second ENTSO-E run
        self.assertEqual(self.calls['entsoe'], 1)
        self.nd = block()                                  # netztransparenz is back
        self.assertTrue(m.refresh_balancing())
        self.assertEqual(self.panel()['mode'], 'ntp')

    def test_fallback_works_right_after_boot(self):
        # CI runners and fresh containers have a small time.monotonic()
        self.nd = {**block(), 'status': {'nrv': 'error', 'afrr': 'ok', 'mfrr': 'ok'}, 'nrv': {}}
        with patch.object(m.time, 'monotonic', return_value=5.0), self.assertLogs('de_power_desk', level='WARNING'):
            self.assertTrue(m.refresh_balancing())
        self.assertEqual(self.calls['entsoe'], 1)

    def test_without_credentials_entsoe(self):
        with patch.object(m.ntp, 'configured', return_value=False):
            self.assertTrue(m.refresh_balancing())
        self.assertEqual(self.panel()['mode'], 'entsoe')
        self.assertEqual(self.calls['ntp'], [])

    def test_older_days_ask_for_settled_values(self):
        old = (datetime.now(BERLIN).date() - timedelta(days=14)).isoformat()
        yesterday = (datetime.now(BERLIN).date() - timedelta(days=1)).isoformat()
        m.fetch_balancing(yesterday, force=True)
        m.fetch_balancing(old, force=True)
        self.assertEqual(self.calls['ntp'], [False, True])
        self.assertEqual(self.calls['entsoe'], 0)

    def test_fingerprint_follows_values_not_timings(self):
        a, b = block(), block()
        b['diag'] = {'other': 1}
        self.assertEqual(m._ntp_fingerprint(a), m._ntp_fingerprint(b))
        b['aep'] = {k: 300.0 for k in b['aep']}
        self.assertNotEqual(m._ntp_fingerprint(a), m._ntp_fingerprint(b))
        self.assertIsNone(m._ntp_fingerprint(None))


if __name__ == '__main__':
    unittest.main()
