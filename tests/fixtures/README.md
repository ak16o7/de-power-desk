# Live XML regressions

Fetched on 11 Sep 2026 from the official ENTSO-E web API, request period 10 Sep 2026
Europe/Berlin. The files contain public market data and no API token.

- live_A80.xml: BERGKAMEN_A, 717 MW nominal, 640 MW available, 77 MW restriction; 3:0, complete dotted resource fields.
- live_A77.xml: Global Tech I, 400 MW nominal and 0 MW available.
- live_A67.xml: 50Hertz aFRR central selection, standard product; first down point 575.009 MW offered, 6.9265 MW activated, 0 MW unavailable.
- live_A60.xml: 50Hertz mFRR scheduled; 0 MW secondary quantities for both directions in A03 blocks.
- live_A47.xml: 50Hertz generic mFRR; offered quantities without secondary activation. Must not replace the A60/A61 zeros.

Source/format: https://documenter.getpostman.com/view/7009892/2s93JtP3F6 and https://gitlab.entsoe.eu/transparency/xml-examples .
- live_A80_above_nominal.xml and live_A80_coo_outage.xml: COO 1 T (Belgium), fetched on 1 Dec 2026, request period 30 Nov 2026. Nominal 158 MW; in the window 30 Nov 12:30–19:30 UTC ENGIE reports 173 MW available (above nominal), from 19:30 UTC 0 MW available.
