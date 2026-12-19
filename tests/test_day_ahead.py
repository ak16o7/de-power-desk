"""Day-ahead prices (ENTSO-E A44, DE-LU) in the balancing panel."""
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from app import main as m
from test_refresh_lanes import block

FIX = Path(__file__).parent / 'fixtures'
BERLIN, UTC = m.BERLIN, m.UTC


def a44(series):
    """A44 document; series: (sequence or None, resolution, curve, start UTC, end UTC, [(position, price)])."""
    ts = ''
    for seq, res, curve, start, end, pts in series:
        seq_xml = f'<classificationSequence_AttributeInstanceComponent.position>{seq}</classificationSequence_AttributeInstanceComponent.position>' if seq else ''
        points = ''.join(f'<Point><position>{p}</position><price.amount>{v}</price.amount></Point>' for p, v in pts)
        ts += (f'<TimeSeries><mRID>1</mRID><auction.type>A01</auction.type><contract_MarketAgreement.type>A01</contract_MarketAgreement.type>{seq_xml}'
               f'<curveType>{curve}</curveType><Period><timeInterval><start>{start}</start><end>{end}</end></timeInterval>'
               f'<resolution>{res}</resolution>{points}</Period></TimeSeries>')
    return f'<Publication_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-3:publicationdocument:7:3">{ts}</Publication_MarketDocument>'.encode()


class ParseTests(unittest.TestCase):
    def test_live_de_lu_takes_sequence_1(self):
        prices = m.parse_day_ahead_prices((FIX / 'live_A44_DE_LU.xml').read_bytes())
        t0 = datetime(2026, 11, 30, 23, tzinfo=UTC)
        self.assertEqual(len(prices), 96)
        # sequence 1 (SDAC); sequence 2 starts with 195.01
        self.assertEqual([prices[t0 + i * m.Q15] for i in range(3)], [186.51, 187.48, 191.66])
        self.assertEqual((min(prices.values()), max(prices.values())), (170.28, 273.5))

    def test_compressed_curve_holds_until_the_next_position(self):
        prices = m.parse_day_ahead_prices(a44([('1', 'PT15M', 'A03', '2026-11-30T23:00Z', '2026-12-01T00:00Z', [(1, 50.0), (3, 60.0)])]))
        self.assertEqual(list(prices.values()), [50.0, 50.0, 60.0, 60.0])

    def test_hourly_prices_cover_four_quarter_hours(self):
        prices = m.parse_day_ahead_prices(a44([(None, 'PT60M', 'A01', '2025-06-14T22:00Z', '2025-06-15T00:00Z', [(1, 10.0), (2, -5.0)])]))
        self.assertEqual(list(prices.values()), [10.0] * 4 + [-5.0] * 4)

    def test_other_sequences_alone_are_not_the_day_ahead_price(self):
        self.assertEqual(m.parse_day_ahead_prices(a44([('2', 'PT15M', 'A01', '2026-11-30T23:00Z', '2026-11-30T23:15Z', [(1, 9.0)])])), {})


class CacheTests(unittest.TestCase):
    d = datetime(2026, 12, 1).date()

    def setUp(self):
        m.CACHE.clear()
        m.DA_LAST_GOOD.clear()
        m.DA_FAILED.clear()
        self.start, self.end, _ = m.day_bounds(self.d.isoformat())
        self.calls = 0

    def fetch(self, content=None, error=None):
        def request(params, start, end):
            self.calls += 1
            self.assertEqual((params['documentType'], params['in_Domain'], params['out_Domain']), ('A44', m.AREAS['DE_LU'], m.AREAS['DE_LU']))
            if error:
                raise error
            return content
        return patch.object(m, 'entsoe_request', side_effect=request)

    def test_a_complete_day_is_fetched_once(self):
        with self.fetch((FIX / 'live_A44_DE_LU.xml').read_bytes()):
            prices, status = m.day_ahead_prices(self.d, self.start, self.end)
            again, _ = m.day_ahead_prices(self.d, self.start, self.end)
        self.assertEqual((status, len(prices), self.calls), ('ok', 96, 1))
        self.assertIs(again, prices)

    def test_cache_only_reads_never_call_entsoe(self):
        with self.fetch(b''):
            self.assertEqual(m.day_ahead_prices(self.d, self.start, self.end, fetch=False), ({}, 'pending'))
        self.assertEqual(self.calls, 0)

    def test_not_yet_published_and_failures_do_not_break_the_panel(self):
        with self.fetch(error=LookupError('No matching data found')):
            self.assertEqual(m.day_ahead_prices(self.d, self.start, self.end), ({}, 'no_data'))
        m.CACHE.clear()
        with self.fetch(error=RuntimeError('ENTSO-E API: HTTP 503')), self.assertLogs('de_power_desk', level='WARNING'):
            self.assertEqual(m.day_ahead_prices(self.d, self.start, self.end), ({}, 'error'))
            self.assertEqual(m.day_ahead_prices(self.d, self.start, self.end), ({}, 'error'))
        self.assertEqual(self.calls, 2)   # the error is cached for a minute

    def test_a_failure_is_retried_after_a_minute(self):
        now = [1000.0]
        with patch.object(m.time, 'time', side_effect=lambda: now[0]), \
                self.fetch(error=RuntimeError('ENTSO-E API: connectTimeout')), self.assertLogs('de_power_desk', level='WARNING'):
            m.day_ahead_prices(self.d, self.start, self.end)
            now[0] += 30
            m.day_ahead_prices(self.d, self.start, self.end)
            now[0] += 31
            m.day_ahead_prices(self.d, self.start, self.end)
        self.assertEqual(self.calls, 2)

    def test_known_prices_survive_a_failed_refetch(self):
        with self.fetch((FIX / 'live_A44_DE_LU.xml').read_bytes()):
            good, _ = m.day_ahead_prices(self.d, self.start, self.end)
        m.CACHE.clear()                     # 6 h later: expired
        with self.fetch(error=RuntimeError('ENTSO-E API: connectTimeout')), self.assertLogs('de_power_desk', level='WARNING'):
            prices, status = m.day_ahead_prices(self.d, self.start, self.end)
        self.assertEqual((status, prices), ('ok', good))


class FallbackTests(unittest.TestCase):
    """ENTSO-E has no prices for a day: Energy-Charts (same SDAC result, via SMARD) fills in."""
    d = datetime(2026, 12, 1).date()

    def setUp(self):
        m.CACHE.clear()
        m.DA_LAST_GOOD.clear()
        m.DA_FAILED.clear()
        self.start, self.end, _ = m.day_bounds(self.d.isoformat())
        self.day = {self.start + i * m.Q15: 100.0 + i for i in range(96)}
        for p in (patch.object(m, 'API_KEY', 'k'),
                  patch.object(m, 'entsoe_request', side_effect=LookupError('No matching data found'))):
            p.start()
            self.addCleanup(p.stop)

    def test_a_day_missing_at_entsoe_comes_from_energy_charts(self):
        with patch.object(m, 'energy_charts_day_ahead', return_value=self.day):
            prices, status = m.day_ahead_prices(self.d, self.start, self.end)
        self.assertEqual((status, len(prices)), ('fallback', 96))
        p = m.with_day_ahead({'kpi': {}, 'series': {}}, self.d, self.start, self.end, fetch=False)
        self.assertEqual(len(p['series']['Day-ahead price']), 96)
        self.assertEqual(p['sources']['DA_EC']['state'], 'fallback')
        self.assertNotIn('DA', p['sources'])
        self.assertEqual(p['kpi']['da_day_max_eur_mwh'], 195.0)

    def test_entsoe_replaces_the_fallback_once_it_has_the_day(self):
        with patch.object(m, 'energy_charts_day_ahead', return_value=self.day):
            m.day_ahead_prices(self.d, self.start, self.end)
        m.CACHE.clear()                     # 10 min later: ENTSO-E is asked again
        with patch.object(m, 'entsoe_request', return_value=(FIX / 'live_A44_DE_LU.xml').read_bytes()):
            prices, status = m.day_ahead_prices(self.d, self.start, self.end)
        self.assertEqual((status, prices[self.start]), ('ok', 186.51))

    def test_an_incomplete_fallback_is_not_used(self):
        with patch.object(m, 'energy_charts_day_ahead', return_value=dict(list(self.day.items())[:10])):
            self.assertEqual(m.day_ahead_prices(self.d, self.start, self.end), ({}, 'no_data'))

    def test_a_failure_stays_visible_between_fetches(self):
        with patch.object(m, 'energy_charts_day_ahead', side_effect=RuntimeError('HTTP 503')), \
                self.assertLogs('de_power_desk', level='WARNING'):
            m.day_ahead_prices(self.d, self.start, self.end)
        m.CACHE.clear()                     # the minute's entry expired, the next fetch has not run yet
        self.assertEqual(m.day_ahead_prices(self.d, self.start, self.end, fetch=False), ({}, 'no_data'))
        p = m.with_day_ahead({'kpi': {}, 'series': {}}, self.d, self.start, self.end, fetch=False)
        self.assertEqual(p['sources']['DA']['state'], 'no_data')

    def test_energy_charts_answer_is_read_in_the_day_only(self):
        t0 = int(self.start.timestamp())
        body = {'unix_seconds': [t0 - 900, t0, t0 + 900, t0 + 1800], 'price': [1.0, 109.22, None, 112.08]}
        resp = type('R', (), {'raise_for_status': lambda self: None, 'json': lambda self: body})()
        with patch.object(m.SESSION, 'get', return_value=resp) as get:
            prices = m.energy_charts_day_ahead(self.start, self.end)
        self.assertEqual(prices, {self.start: 109.22, self.start + 2 * m.Q15: 112.08})
        self.assertEqual(get.call_args.kwargs['params']['bzn'], 'DE-LU')


class PanelTests(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()
        m.DA_LAST_GOOD.clear()
        m.DA_FAILED.clear()
        m.BALANCING_STATE.update(fp=None, day=None, fallback_at=None)

    def test_kpis_compare_the_same_quarter_hour(self):
        d = datetime(2026, 11, 30).date()
        start, end, _ = m.day_bounds(d.isoformat())
        t = datetime(2026, 11, 30, 21, 30, tzinfo=BERLIN).astimezone(UTC)
        prices = {t - m.Q15: 300.0, t: 250.0, t + m.Q15: 100.0}
        m.CACHE.set(m.cache_key('da_prices', d), (prices, 'ok'), 60)
        p = m.with_day_ahead(m.build_balancing_ntp(d, start, end, block()), d, start, end)
        k = p['kpi']
        self.assertEqual((k['imbalance_price_eur_mwh'], k['da_price_eur_mwh']), (291.38, 250.0))
        self.assertEqual(k['rebap_minus_da_eur_mwh'], 41.38)
        self.assertEqual((k['da_day_avg_eur_mwh'], k['da_day_max_eur_mwh'], k['da_day_min_eur_mwh']), (216.67, 300.0, 100.0))
        self.assertEqual(len(p['series']['Day-ahead price']), 3)
        self.assertEqual(p['sources']['DA']['state'], 'ok')

    def test_balancing_refresh_does_not_wait_for_entsoe_and_picks_the_prices_up_later(self):
        start, end, d = m.day_bounds(None)
        t = start          # the first quarter-hour: never in the future, whatever the time of day (10:00 failed before 10:00)
        nd = {**block(), 'nrv': {t: -310.0}, 'aep': {t: 291.38}, 'afrr_up': {}, 'afrr_down': {}, 'mfrr_up': {}, 'mfrr_down': {}}
        with patch.object(m.ntp, 'configured', return_value=True), patch.object(m.ntp, 'fetch_block', return_value=nd), \
                patch.object(m, 'entsoe_request', side_effect=AssertionError('balancing must not call ENTSO-E')):
            self.assertTrue(m.refresh_balancing())
            panel = m.CACHE.get(m.cache_key('balancing', d))
            self.assertEqual(panel['series']['Day-ahead price'], [])
            self.assertNotIn('DA', panel['sources'])               # pending: no warning chip
            self.assertFalse(m.refresh_balancing())               # nothing new
            m.CACHE.set(m.cache_key('da_prices', d), ({t: 120.0}, 'partial'), 60)   # slow lane delivered
            self.assertTrue(m.refresh_balancing())                # same netztransparenz data, new prices
            k = m.CACHE.get(m.cache_key('balancing', d))['kpi']
        self.assertEqual((k['da_price_eur_mwh'], k['rebap_minus_da_eur_mwh']), (120.0, 171.38))

    def test_slow_lane_checks_every_minute(self):
        self.assertLessEqual(dict(m.BackgroundRefresher.SCHEDULE)['day_ahead'], 60)

    def test_slow_lane_fetches_todays_prices(self):
        start, end, d = m.day_bounds(None)
        with patch.object(m, 'entsoe_request', return_value=a44([('1', 'PT15M', 'A03', start.strftime('%Y-%m-%dT%H:%MZ'),
                                                                     end.strftime('%Y-%m-%dT%H:%MZ'), [(1, 80.0)])])):
            m.BackgroundRefresher().jobs()['day_ahead']()
        prices, status = m.CACHE.get(m.cache_key('da_prices', d))
        self.assertEqual((status, len(prices), set(prices.values())), ('ok', int((end - start) / m.Q15), {80.0}))


if __name__ == '__main__':
    unittest.main()
