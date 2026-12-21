"""Fixed ENTSO-E documents (day-ahead forecasts, 08:00 snapshot, day-ahead
schedules) are cached once they cover the whole day; moving ones never are."""
import threading
import time
import unittest
from datetime import datetime
from unittest.mock import patch

from app import main as m

UTC = m.UTC


def doc(start, end, res='PT15M', psrs=('B16',)):
    """A69-like document: one series per psr type from start to end (UTC)."""
    n = int((end - start).total_seconds() // m.parse_iso_duration(res).total_seconds())
    ts = ''.join(
        f'<TimeSeries><businessType>A93</businessType><MktPSRType><psrType>{p}</psrType></MktPSRType><curveType>A01</curveType>'
        f'<Period><timeInterval><start>{start:%Y-%m-%dT%H:%MZ}</start><end>{end:%Y-%m-%dT%H:%MZ}</end></timeInterval>'
        f'<resolution>{res}</resolution>'
        + ''.join(f'<Point><position>{i + 1}</position><quantity>{100 + i}</quantity></Point>' for i in range(n))
        + '</Period></TimeSeries>' for p in psrs)
    return f'<GL_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-6:generationloaddocument:3:0">{ts}</GL_MarketDocument>'.encode()


class FixedDocTests(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()
        self.start, self.end, _ = m.day_bounds('2026-12-01')
        self.calls = 0

    def request(self, content):
        def fake(params, start, end):
            self.calls += 1
            return content
        return patch.object(m, 'entsoe_request', side_effect=fake)

    def test_a_whole_day_is_fetched_once(self):
        params = {'documentType': 'A69', 'processType': 'A01', 'in_Domain': m.AREAS['DE']}
        with self.request(doc(self.start, self.end, psrs=('B16', 'B18', 'B19'))):
            first = m.entsoe_fixed(params, self.start, self.end)
            again = m.entsoe_fixed(params, self.start, self.end)
        self.assertEqual(self.calls, 1)
        self.assertIs(again, first)

    def test_wind_and_solar_forecast_waits_for_all_three_technologies(self):
        params = {'documentType': 'A69', 'processType': 'A40', 'in_Domain': m.AREAS['DE']}
        with self.request(doc(self.start, self.end, psrs=('B18',))):   # 07:33: only offshore is out
            m.entsoe_fixed(params, self.start, self.end)
            m.entsoe_fixed(params, self.start, self.end)
        self.assertEqual(self.calls, 2)

    def test_a_partial_day_is_fetched_every_time(self):
        params = {'documentType': 'A69', 'processType': 'A40', 'in_Domain': m.AREAS['DE']}
        half = datetime(2026, 12, 1, 11, tzinfo=UTC)
        with self.request(doc(self.start, half)):
            m.entsoe_fixed(params, self.start, self.end)
            m.entsoe_fixed(params, self.start, self.end)
        self.assertEqual(self.calls, 2)

    def test_one_short_series_keeps_the_document_open(self):
        whole, short = doc(self.start, self.end, psrs=('B16',)), doc(self.start, datetime(2026, 12, 1, 11, tzinfo=UTC), psrs=('B19',))
        merged = whole.replace(b'</GL_MarketDocument>', short[short.index(b'<TimeSeries>'):])
        self.assertFalse(m.covers_day(merged, self.start, self.end))
        self.assertTrue(m.covers_day(whole, self.start, self.end))

    def test_hourly_documents_count_to_the_end_of_their_last_hour(self):
        self.assertTrue(m.covers_day(doc(self.start, self.end, res='PT60M'), self.start, self.end))

    def test_no_data_is_not_cached(self):
        params = {'documentType': 'A69', 'processType': 'A40', 'in_Domain': m.AREAS['DE']}
        with patch.object(m, 'entsoe_request', side_effect=LookupError('No matching data found')) as req:
            for _ in range(2):
                with self.assertRaises(LookupError):
                    m.entsoe_fixed(params, self.start, self.end)
        self.assertEqual(req.call_count, 2)


class WhichDocumentsTests(unittest.TestCase):
    """Only the fixed documents go through the cache; actuals and the latest forecast never."""
    def setUp(self):
        m.CACHE.clear()
        self.direct, self.fixed = [], []
        empty = doc(*m.day_bounds('2026-12-01')[:2])
        self.patches = [
            patch.object(m, 'entsoe_request', side_effect=lambda p, s, e: (self.direct.append(p), empty)[1]),
            patch.object(m, 'entsoe_fixed', side_effect=lambda p, s, e: (self.fixed.append(p), empty)[1]),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def kinds(self, calls):
        return sorted(f"{p['documentType']}/{p.get('processType') or p.get('contract_MarketAgreement.Type') or ''}" for p in calls)

    def test_renewables(self):
        with patch.object(m, 'GAPFILL', False):
            m.fetch_renewables('2026-12-01', force=True)
        self.assertEqual(self.kinds(self.fixed), ['A69/A01', 'A69/A40'])
        self.assertIn('A75/A16', self.kinds(self.direct))
        self.assertIn('A69/A18', self.kinds(self.direct))

    def test_borders_day_ahead_schedules_only(self):
        m._one_flow('A09', 'FR', 'DE_LU', *m.day_bounds('2026-12-01')[:2], 'A01')
        m._one_flow('A09', 'FR', 'DE_LU', *m.day_bounds('2026-12-01')[:2], 'A05')
        m._one_flow('A11', 'FR', 'DE_LU', *m.day_bounds('2026-12-01')[:2])
        self.assertEqual(self.kinds(self.fixed), ['A09/A01'])
        self.assertEqual(self.kinds(self.direct), ['A09/A05', 'A11/'])


class ParallelTests(unittest.TestCase):
    def test_renewables_calls_run_side_by_side(self):
        m.CACHE.clear()
        empty = doc(*m.day_bounds('2026-12-01')[:2])
        running, peak, lock = [0], [0], threading.Lock()

        def slow(params, start, end):
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
            time.sleep(0.2)
            with lock:
                running[0] -= 1
            return empty
        with patch.object(m, 'entsoe_request', side_effect=slow), patch.object(m, 'GAPFILL', False):
            t = time.time()
            m.fetch_renewables('2026-12-01', force=True)
        self.assertEqual(peak[0], 4)
        self.assertLess(time.time() - t, 0.6)   # not 4 x 0.2 s


class RecentDocTests(unittest.TestCase):
    """Borders every 2 min: physical flows each run, total schedules every other run."""
    def setUp(self):
        m.CACHE.clear()
        self.calls = []
        self.p = patch.object(m, 'entsoe_request', side_effect=lambda p, s, e: (self.calls.append(p['documentType'] + '/' + p.get('contract_MarketAgreement.Type', '')), doc(s, e))[1])
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def run_borders_once(self):
        start, end, _ = m.day_bounds('2026-12-01')
        for doc_type, contract in (('A11', None), ('A09', 'A05')):
            m._one_flow(doc_type, 'FR', 'DE_LU', start, end, contract)

    def test_total_schedules_every_other_run(self):
        now = [1000.0]
        with patch.object(m.time, 'time', side_effect=lambda: now[0]):
            for _ in range(4):               # runs at 0, 120, 240, 360 s
                self.run_borders_once()
                now[0] += 120
        self.assertEqual(self.calls.count('A11/'), 4)
        self.assertEqual(self.calls.count('A09/A05'), 2)

    def test_errors_are_not_reused(self):
        self.p.stop()
        start, end, _ = m.day_bounds('2026-12-01')
        with patch.object(m, 'entsoe_request', side_effect=RuntimeError('ENTSO-E API: connectTimeout')) as req, self.assertLogs('de_power_desk', level='WARNING'):
            for _ in range(2):
                self.assertEqual(m._one_flow('A09', 'FR', 'DE_LU', start, end, 'A05'), ({}, 'error'))
        self.assertEqual(req.call_count, 2)
        self.p.start()


if __name__ == '__main__':
    unittest.main()
