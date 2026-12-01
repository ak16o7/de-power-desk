import unittest
from pathlib import Path
from unittest.mock import patch
from app import main as m

FIX = Path(__file__).parent / 'fixtures'


def rows(name):
    return m._parse_outage_docs((FIX / name).read_bytes(), 'BE', 'A80')


class AboveNominalTests(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()

    def test_available_above_nominal_is_zero_not_unknown(self):
        row = rows('live_A80_above_nominal.xml')[0]
        self.assertEqual((row['nominal'], row['available'], row['unavailable']), (158.0, 173.0, 0.0))
        self.assertEqual(row['quality'], 'ok')

    def test_missing_nominal_stays_unknown(self):
        b = (FIX / 'live_A80_above_nominal.xml').read_bytes().replace(b'158.0', b'NaN')
        row = m._parse_outage_docs(b, 'BE', 'A80')[0]
        self.assertIsNone(row['unavailable'])
        self.assertEqual(row['quality'], 'unknown_capacity')

    def test_coo_day_stays_complete(self):
        be = rows('live_A80_above_nominal.xml') + rows('live_A80_coo_outage.xml')
        pages = lambda z, d, *a: (be, 'ok', 1) if (z, d) == ('BE', 'A80') else ([], 'no_data', 0)
        with patch.object(m, '_fetch_outage_pages', side_effect=pages):
            r = m.fetch_outages('2026-11-30', True)
        self.assertTrue(r['kpi']['coverage_complete'])
        self.assertEqual(r['kpi']['unknown_capacity_events'], 0)
        self.assertTrue(r['zones']['BE']['complete'])
        self.assertEqual(len(r['total_series']), 96)
        be_mw = {p['t']: p['v'] for p in r['series']['BE']}
        self.assertEqual(be_mw['2026-11-30T15:00:00+01:00'], 0)    # 14:00 UTC: above-nominal window
        self.assertEqual(be_mw['2026-11-30T21:00:00+01:00'], 158)  # 20:00 UTC: outage
        window = [n for n in r['notices'] if n['start'].startswith('2026-11-30T12:30')]
        self.assertTrue(all(not n['active'] for n in window))


if __name__ == '__main__':
    unittest.main()
