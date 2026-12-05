"""5.10.6/5.10.7: balancing energy exchanged across borders as its own line in
the balancing energy chart: aFRR through PICASSO and IGCC (netztransparenz
SRL-Optimierung) plus mFRR through MARI (MRL-Optimierung)."""
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from app import main as m
from app import ntp

HEAD = ('Datum;Zeitzone;von;bis;Datenkategorie;Datentyp;Einheit;50Hertz (Positiv);Amprion (Positiv);TenneT TSO (Positiv);'
        'TransnetBW (Positiv);Deutschland (Positiv);50Hertz (Negativ);Amprion (Negativ);TenneT TSO (Negativ);TransnetBW (Negativ);Deutschland (Negativ)\n')
XB_CSV = HEAD + ('02.12.2026;UTC;18:15;18:30;SRL Optimierung;Betrieblich;MW;0;0;0;0;640,000;0;0;0;0;28,000\n'
                 '02.12.2026;UTC;18:30;18:45;SRL Optimierung;Betrieblich;MW;0;0;0;0;10,000;0;0;0;0;53,000\n')
XM_CSV = HEAD + ('02.12.2026;UTC;18:15;18:30;MRL Optimierung;Betrieblich;MW;0;0;0;0;100,000;0;0;0;0;0,000\n'
                 '02.12.2026;UTC;18:30;18:45;MRL Optimierung;Betrieblich;MW;0;0;0;0;0,000;0;0;0;0;0,000\n')
NRV_CSV = ('Datum;Zeitzone;von;bis;Datenkategorie;Datentyp;Einheit;Deutschland\n'
           '02.12.2026;UTC;18:15;18:30;NRV-Saldo;Betrieblich;MW;651,000\n'
           '02.12.2026;UTC;18:30;18:45;NRV-Saldo;Betrieblich;MW;100,000\n')
START = datetime(2026, 12, 2, tzinfo=m.UTC)
T = datetime(2026, 12, 2, 18, 15, tzinfo=m.UTC)


class CrossBorderTests(unittest.TestCase):
    def fetch(self, xb, xm=XM_CSV):
        def fake_get(session, path, s, e, diag=None):
            for key, v in (('SRLOptimierung', xb), ('MRLOptimierung', xm)):
                if key in path:
                    if isinstance(v, Exception):
                        raise v
                    return v
            if 'NRVSaldo' in path:
                return NRV_CSV
            raise LookupError('no data')
        with patch.object(ntp, '_get', side_effect=fake_get):
            return ntp.fetch_block(START, START + timedelta(days=1))

    def test_parsed_as_up_and_down_and_kept_out_of_the_core_status(self):
        b = self.fetch(XB_CSV)
        self.assertEqual((b['xb_up'][T], b['xb_down'][T]), (640.0, 28.0))
        self.assertEqual((b['xm_up'][T], b['xm_down'][T]), (100.0, 0.0))
        self.assertEqual((b['xb_status'], b['xm_status']), ('ok', 'ok'))
        self.assertFalse({'xb', 'xm'} & set(b['status']))
        self.assertFalse({'xb', 'xm'} & set(b['quality']))

    def test_a_failure_never_breaks_the_block(self):
        b = self.fetch(RuntimeError('HTTP 500'))
        self.assertEqual((b['xb_status'], b['status']['nrv'], b['xb_up']), ('error', 'ok', {}))

    def series(self, b):
        panel = m.build_balancing_ntp(START.date(), START, START + timedelta(days=1), b)
        return {p['t'][11:16]: p['v'] for p in panel['series']['Across borders']}

    def test_net_series_adds_aFRR_and_mFRR_in_the_sign_of_the_nrv(self):
        self.assertEqual(self.series(self.fetch(XB_CSV)), {'19:15': 712.0, '19:30': -43.0})   # Berlin; + = from abroad

    def test_without_MARI_the_aFRR_part_stands(self):
        b = self.fetch(XB_CSV, RuntimeError('HTTP 500'))
        self.assertEqual(b['xm_status'], 'error')
        self.assertEqual(self.series(b), {'19:15': 612.0, '19:30': -43.0})

    def test_components_are_sent_separately_for_the_hover(self):
        b = self.fetch(XB_CSV)
        panel = m.build_balancing_ntp(START.date(), START, START + timedelta(days=1), b)
        get = lambda n: {p['t'][11:16]: p['v'] for p in panel['series'][n]}
        self.assertEqual(get('aFRR across borders'), {'19:15': 612.0, '19:30': -43.0})
        self.assertEqual(get('mFRR across borders'), {'19:15': 100.0, '19:30': 0.0})

    def test_chart_three_lines_split_in_the_hover_and_mFRR_as_markers(self):
        root = Path(__file__).resolve().parents[1] / 'app' / 'static'
        js = (root / 'app.js').read_text()
        self.assertIn("regKeys = [lk(tr('nrv'), cN, 'dot'), lk(tr('domestic'), cA), lk(tr('xb'), cX)];", js)
        self.assertIn("`${fmt(va + vb)} MW · aFRR ${fmt(va)} · mFRR ${fmt(vb)}`", js)
        self.assertIn("symbol: 'triangle-down'", js)
        self.assertIn("meta: { decor: true } });", js)                    # markers stay out of the hover table
        self.assertIn("kind: 'tri', toggle: false", js)
        self.assertIn("cX = cssVar('--s5')", js)
        self.assertEqual((root / 'style.css').read_text().count('--s5:'), 3)   # dark and both light blocks
