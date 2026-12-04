"""v5.6: Systembilanz panel - one quantity in one unit, freshest source per
quarter-hour, self-labelled subplots, short description, methodology folded."""
import re
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app import main as m

T0 = datetime(2026, 9, 28, 12, 0, tzinfo=m.BERLIN).astimezone(m.UTC)
Q = timedelta(minutes=15)
COLS = ('50Hertz', 'Amprion', 'TenneT TSO', 'TransnetBW')


class NrvFallbackTests(unittest.TestCase):
    def test_mtu_not_covered_by_all_rz_columns_falls_back_to_nrv(self):
        a86 = {a: {T0: 1.0} for a in m.BALANCING_AREAS}
        total = {T0: 4.0}
        rz = {c: {T0 + Q: 40.0} for c in COLS}
        rz['Amprion'] = {}                                   # Amprion RZ not yet published for T0+Q
        nrv = {T0: 999.0, T0 + Q: 160.0, T0 + 2 * Q: -80.0}
        out = m.imbalance_nowcast(a86, rz, total, nrv)
        # T0 is official (A86) and never overwritten; T0+Q/T0+2Q from -NRV/4
        self.assertEqual(out, {T0 + Q: -40.0, T0 + 2 * Q: 20.0})

    def test_per_area_values_win_over_nrv(self):
        a86 = {a: {} for a in m.BALANCING_AREAS}
        rz = {c: {T0: 40.0} for c in COLS}
        out = m.imbalance_nowcast(a86, rz, {}, {T0: 999.0})
        self.assertEqual(out, {T0: -40.0})

    def test_without_a86_the_whole_day_comes_from_nrv(self):
        out = m.imbalance_nowcast({}, {}, {}, {T0: 100.0, T0 + Q: -100.0})
        self.assertEqual(out, {T0: -25.0, T0 + Q: 25.0})
        self.assertEqual(list(out), sorted(out))


class SystembilanzPanelTests(unittest.TestCase):
    js = Path('app/static/app.js').read_text(encoding='utf-8')
    html = TestClient(m.app).get('/').text

    def render_sys(self):
        a = self.js.index('function renderSys()')
        return self.js[a:self.js.index('const RENDER =', a)]

    def test_one_unit_and_nrv_only_in_the_regelenergie_chart(self):
        f = self.render_sys()
        self.assertIn('q.v * 4', f)                           # ENTSO-E fallback: A86 MWh per 15 min -> MW
        self.assertIn("s['System balance MW']", f)            # v5.8.8: -NRV-Saldo in MW from netztransparenz
        self.assertNotIn('(MWh)', f)
        # v5.7: NRV-Saldo next to aFRR/mFRR (same German sign: + = hochregeln); checked again in 5.10.5:
        # the gap to aFRR + mFRR is the cross-border part, often most of the NRV, so the line stays
        self.assertIn("lk(tr('nrv'), cN, 'dot')", f)
        self.assertIn("head('chSys', tr('sysTitle'), tr(ntpMode ? 'sysNoteNtp' : 'sysNote')", f)
        self.assertIn("sysNoteNtp: ['MW · + lang, − kurz · = −NRV-Saldo', 'MW · + long, − short · = −NRV balance']", self.js)
        self.assertIn("head('chReg', tr('regTitle'), tr('regNote')", f)
        for pair in ("sysNote: ['MW · + lang, − kurz', 'MW · + long, − short']", "regNote: ['MW · + = hochregeln (System kurz)', 'MW · + = upward regulation (system short)']"):
            self.assertIn(pair, self.js)

    def test_description_is_short_and_methodology_folded(self):
        p = re.search(r'<h2><span data-lang="de">Systembilanz, reBAP &amp; Regelenergie</span>.*?</h2>\s*<p><span data-lang="de">(.*?)</span>', self.html, re.S).group(1)
        self.assertLess(len(p), 140)
        self.assertNotIn('RZ-Saldo', p)
        self.assertNotIn('ENTSO-E', p)                       # v5.8.8: ENTSO-E is only the fallback
        self.assertIn('<details class="method" id="methSys">', self.html)
        self.assertIn('id="srcSysAll"', self.html)
        # only problems as chips; the English 'nur Reserve' chip is gone
        self.assertNotIn('nur Reserve', self.js)
        self.assertIn("stateCls(v.state) !== 'ok'", self.render_sys())


if __name__ == '__main__':
    unittest.main()
