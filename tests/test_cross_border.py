"""5.10.6: aFRR exchanged across borders (PICASSO and IGCC, netztransparenz
SRL-Optimierung) as its own line in the balancing energy chart."""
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
NRV_CSV = ('Datum;Zeitzone;von;bis;Datenkategorie;Datentyp;Einheit;Deutschland\n'
           '02.12.2026;UTC;18:15;18:30;NRV-Saldo;Betrieblich;MW;651,000\n'
           '02.12.2026;UTC;18:30;18:45;NRV-Saldo;Betrieblich;MW;100,000\n')
START = datetime(2026, 12, 2, tzinfo=m.UTC)
T = datetime(2026, 12, 2, 18, 15, tzinfo=m.UTC)


class CrossBorderTests(unittest.TestCase):
    def fetch(self, xb):
        def fake_get(session, path, s, e, diag=None):
            if 'SRLOptimierung' in path:
                if isinstance(xb, Exception):
                    raise xb
                return xb
            if 'NRVSaldo' in path:
                return NRV_CSV
            raise LookupError('no data')
        with patch.object(ntp, '_get', side_effect=fake_get):
            return ntp.fetch_block(START, START + timedelta(days=1))

    def test_parsed_as_up_and_down_and_kept_out_of_the_core_status(self):
        b = self.fetch(XB_CSV)
        self.assertEqual((b['xb_up'][T], b['xb_down'][T]), (640.0, 28.0))
        self.assertEqual(b['xb_status'], 'ok')
        self.assertNotIn('xb', b['status'])
        self.assertNotIn('xb', b['quality'])

    def test_a_failure_never_breaks_the_block(self):
        b = self.fetch(RuntimeError('HTTP 500'))
        self.assertEqual((b['xb_status'], b['status']['nrv'], b['xb_up']), ('error', 'ok', {}))

    def test_net_series_in_the_sign_of_the_nrv(self):
        b = self.fetch(XB_CSV)
        panel = m.build_balancing_ntp(START.date(), START, START + timedelta(days=1), b)
        xb = {p['t'][11:16]: p['v'] for p in panel['series']['aFRR cross-border']}
        self.assertEqual(xb, {'19:15': 612.0, '19:30': -43.0})        # Berlin; + = covered from abroad
        self.assertIn('aFRR cross-border', panel['series'])

    def test_chart_draws_it_dashed_next_to_afrr_only_when_present(self):
        js = (Path(__file__).resolve().parents[1] / 'app' / 'static' / 'app.js').read_text()
        self.assertIn("lk(tr('xb'), cA, 'dash')", js)
        self.assertIn("...(xbPts.length ? [xbPts] : [])", js)
