"""Refit the direction model of the live box and write app/nrv_direction.json.

    NTP_CLIENT_ID=... NTP_CLIENT_SECRET=... python scripts/nrv_direction_fit.py [--days 60]

Needs numpy (pip install numpy); the app itself does not. Loads the minute NRV
balance and the quarter-hour NRV balance (operational) of the last --days days
from netztransparenz.de and fits one logistic regression per lead time k, the
minutes from the end of the newest published minute to the start of the target
quarter-hour (k = 7 is the decision at gate closure with 2 minutes delay).
Features come from app.main.nrv_features, so the fit and the app use the same
formula. Prints the holdout result (last third) per k; the stored weights are
fitted on all days.
"""
import argparse
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")
import requests  # noqa: E402

from app import ntp  # noqa: E402
from app.main import nrv_features  # noqa: E402

THRESHOLD = 0.75
MIN, QH = timedelta(minutes=1), timedelta(minutes=15)
FEATURES = ["1", "m1/500", "mean3/500", "mean10/500", "up3-dn3", "q15", "q30", "q45", "sin(h)", "cos(h)"]


def fit(X, y, l2=1e-2):
    w = np.zeros(X.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-X @ w))
        g = X.T @ (p - y) + l2 * w
        H = (X * (p * (1 - p))[:, None]).T @ X + l2 * np.eye(len(w))
        w -= np.linalg.solve(H, g)
    return w


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--out", default=str(ROOT / "app" / "nrv_direction.json"))
    a = ap.parse_args()
    if not ntp.configured():
        raise SystemExit("NTP_CLIENT_ID / NTP_CLIENT_SECRET not set")

    end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=a.days)
    s = requests.Session()
    minutes, t = {}, start - 30 * MIN
    while t < end:
        minutes.update(ntp.fetch_minutes(t, min(t + timedelta(days=4), end), s))
        t += timedelta(days=4)
    qh = ntp._column(ntp._rows(s, "NrvSaldo/NRVSaldo/Betrieblich", start, end, {}), "Deutschland", "NRV-Saldo")
    targets = sorted(t for t, v in qh.items() if v is not None and start <= t < end)
    print(f"{len(minutes)} Minuten, {len(targets)} Viertelstunden, {start:%d.%m.%Y} bis {end - MIN:%d.%m.%Y}")

    models = {}
    for k in range(7, 23):
        rows = [(t, x) for t in targets if (x := nrv_features(minutes, t - k * MIN, t)) is not None]
        T = [r[0] for r in rows]
        X = np.array([r[1] for r in rows])
        y = np.array([qh[t] > 0 for t in T], float)
        split = T[0] + (T[-1] - T[0]) * 2 / 3
        tr = np.array([t < split for t in T])
        te = ~tr
        p = 1 / (1 + np.exp(-X[te] @ fit(X[tr], y[tr])))
        yt = y[te]
        sig = (p >= THRESHOLD) | (p <= 1 - THRESHOLD)
        m = {"k": k, "acc": float(np.mean((p > .5) == yt)), "base": float(max(yt.mean(), 1 - yt.mean())),
             "coverage": float(sig.mean()), "hit": float(np.mean((p[sig] > .5) == yt[sig])) if sig.any() else None,
             "n_test": int(te.sum()), "w": [round(float(v), 5) for v in fit(X, y)]}
        models[str(k)] = m
        hit = "-" if m["hit"] is None else f"{m['hit']:.0%}"
        print(f"k={k:2}: Test {m['n_test']}, Richtung {m['acc']:.0%} (Basis {m['base']:.0%}), Signal in {m['coverage']:.0%}, davon richtig {hit}")

    out = {"features": FEATURES, "trained": {"from": start.strftime("%d.%m.%Y"), "to": (end - MIN).strftime("%d.%m.%Y")},
           "threshold": THRESHOLD, "models": models}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(f"geschrieben: {a.out}")


if __name__ == "__main__":
    main()
