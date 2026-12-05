"""netztransparenz.de (German TSOs): the balancing panel's primary source.

The four German TSOs publish the block-wide NRV-Saldo, activated aFRR/mFRR,
their reBAP estimate (AEP-Schätzer) and, after settlement, the reBAP here
first. ENTSO-E republishes the same figures later (A86 = -NRV-Saldo, A85 =
AEP-Schätzer, then the settled reBAP weeks after netztransparenz) and lacks
Amprion in A24, so it is only the fallback.

Access needs free API credentials (OAuth2 client credentials) from
https://extranet.netztransparenz.de -> set NTP_CLIENT_ID / NTP_CLIENT_SECRET.
Without them the dashboard falls back to ENTSO-E and says so.

Sign convention (German): NRV-Saldo > 0 = the control block is short
(Unterdeckung, positive balancing energy used); < 0 = long (Überdeckung).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import Any

import requests

TOKEN_URL = "https://identity.netztransparenz.de/users/connect/token"
BASE_URL = os.getenv("NTP_BASE_URL", "https://ds.netztransparenz.de/api/v1/data")
BERLIN = ZoneInfo("Europe/Berlin")


def _credentials() -> tuple[str, str]:
    """Read at call time: app.main loads .env only AFTER importing this module,
    so module-level constants silently disabled netztransparenz for local runs."""
    return os.getenv("NTP_CLIENT_ID", "").strip(), os.getenv("NTP_CLIENT_SECRET", "").strip()
TIMEOUT = int(os.getenv("NTP_HTTP_TIMEOUT", "30"))

UTC = timezone.utc
LOG = logging.getLogger("de_power_desk.ntp")
_OFFSETS = {"UTC": 0, "GMT": 0, "CET": 1, "MEZ": 1, "CEST": 2, "MESZ": 2}

_token: dict[str, Any] = {"value": None, "expires": 0.0}
_token_lock = threading.Lock()
_call_lock = threading.Lock()
_last_call = [0.0]


def configured() -> bool:
    client_id, client_secret = _credentials()
    return bool(client_id and client_secret)


def _get_token(session: requests.Session) -> str:
    with _token_lock:
        if _token["value"] and time.time() < _token["expires"] - 60:
            return _token["value"]
        client_id, client_secret = _credentials()
        r = session.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": client_id,
                                           "client_secret": client_secret}, timeout=TIMEOUT)
        if not r.ok:
            raise RuntimeError(f"netztransparenz token: HTTP {r.status_code}")
        data = r.json()
        _token["value"] = data["access_token"]
        _token["expires"] = time.time() + float(data.get("expires_in", 3600))
        return _token["value"]


# The documentation shows the date range as ".../dateFrom={date}/dateTo={date}"
# without a concrete example. Both readings are tried; the first variant that
# answers is remembered for the rest of the process.
URL_VARIANTS = ("path", "query")
_variant = {"value": None}


def _url(path: str, start: datetime, end: datetime, variant: str) -> str:
    fmt = "%Y-%m-%dT%H:%M:%S"
    f, t = start.astimezone(UTC).strftime(fmt), end.astimezone(UTC).strftime(fmt)
    if variant == "path":
        return f"{BASE_URL}/{path}/{f}/{t}"
    return f"{BASE_URL}/{path}?dateFrom={f}&dateTo={t}"


def _request(session: requests.Session, url: str, token: str) -> requests.Response:
    # Published limit: 2 requests/s per IP; repeated violations block the IP for 2h.
    with _call_lock:
        wait = 0.6 - (time.monotonic() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.monotonic()
        try:
            return session.get(url, headers={"Authorization": f"Bearer {token}", "Accept": "text/csv"}, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise RuntimeError(f"netztransparenz network: {type(e).__name__}") from None


def _get(session: requests.Session, path: str, start: datetime, end: datetime, diag: dict | None = None) -> str:
    token = _get_token(session)
    variants = [_variant["value"]] if _variant["value"] else list(URL_VARIANTS)
    last = None
    for variant in variants:
        r = _request(session, _url(path, start, end, variant), token)
        if r.status_code >= 500:  # sporadic 500s (seen 01.12.2026); one retry
            r = _request(session, _url(path, start, end, variant), token)
        if diag is not None:
            diag.setdefault("http", []).append(f"{variant}:{r.status_code}")
        if r.status_code in (400, 404, 405) and len(variants) > 1:
            last = r
            continue
        if r.status_code == 401:
            _token["value"] = None
            raise RuntimeError("netztransparenz: 401 unauthorized (client id/secret or API scope)")
        if r.status_code == 204 or (r.ok and not r.content.strip()):
            _variant["value"] = variant
            raise LookupError("netztransparenz: no data")
        if not r.ok:
            raise RuntimeError(f"netztransparenz {path}: HTTP {r.status_code}")
        text = r.content.decode("utf-8-sig", "replace")
        if text.lstrip().startswith(("<", "{")) and ";" not in text.splitlines()[0]:
            raise ValueError("netztransparenz: expected CSV, got HTML/JSON")
        _variant["value"] = variant
        if diag is not None:
            diag["variant"] = variant
            diag["columns"] = text.splitlines()[0][:300] if text else ""
        return text
    raise RuntimeError(f"netztransparenz {path}: HTTP {last.status_code if last is not None else '?'} for all URL variants")


def _num(raw: str | None) -> float | None:
    if raw is None:
        return None
    raw = raw.strip()
    if not raw or raw.upper() in ("N.A.", "NA", "N/A", "-"):
        return None
    try:
        return float(raw.replace(".", "").replace(",", ".")) if "," in raw else float(raw)
    except ValueError:
        return None


DEADBAND = "deadband"


def parse_minutes(text: str) -> dict[datetime, Any]:
    """NRV-Saldo minütlich (NrvSaldo/nrvSaldoMinute/Betrieblich): one row per
    minute, keyed by the minute's UTC start. The TSOs withhold values inside
    ±500 MW and publish "-" (DEADBAND here: the balance is small, its sign
    unknown); "N.A." and the like are missing (None)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return {}
    head = [h.strip() for h in lines[0].split(";")]
    try:
        i_day, i_tz, i_from, i_val = head.index("Datum"), head.index("Zeitzone"), head.index("von"), head.index("Deutschland")
    except ValueError:
        raise RuntimeError(f"netztransparenz minute layout changed: {lines[0][:120]}") from None
    out: dict[datetime, Any] = {}
    for ln in lines[1:]:
        c = [x.strip() for x in ln.split(";")]
        if len(c) <= i_val:
            continue
        try:
            local = datetime.strptime(f"{c[i_day]} {c[i_from]}", "%d.%m.%Y %H:%M")
        except ValueError:
            continue
        t = local.replace(tzinfo=timezone.utc) if c[i_tz].upper() == "UTC" else local.replace(tzinfo=BERLIN).astimezone(timezone.utc)
        out[t] = DEADBAND if c[i_val] == "-" else _num(c[i_val])
    return out


def fetch_minutes(start: datetime, end: datetime, session: requests.Session | None = None) -> dict[datetime, Any]:
    """Minute values of the German NRV balance, published with about 2 min delay."""
    return parse_minutes(_get(session or requests.Session(), "NrvSaldo/nrvSaldoMinute/Betrieblich", start, end))


def parse_traffic_light(text: str) -> dict[datetime, str]:
    """NRV traffic light (Ampel): JSON list of {"From", "To", "Value"}, one entry
    per minute, times in UTC. Value as published (BLUE, GREEN_POS, ..., N.A.)."""
    rows = json.loads(text)
    if not isinstance(rows, list):
        raise RuntimeError(f"netztransparenz traffic light layout changed: {str(rows)[:120]}")
    out = {}
    for r in rows:
        if not isinstance(r, dict) or "From" not in r or "Value" not in r:
            raise RuntimeError(f"netztransparenz traffic light layout changed: {str(r)[:120]}")
        out[datetime.fromisoformat(str(r["From"]).replace("Z", "+00:00")).astimezone(UTC)] = str(r["Value"])
    return out


def fetch_traffic_light(start: datetime, end: datetime, session: requests.Session | None = None) -> dict[datetime, str]:
    """The NRV traffic light per minute, published with about 1 min delay."""
    return parse_traffic_light(_get(session or requests.Session(), "TrafficLight", start, end))


def parse_csv(text: str) -> list[dict[str, Any]]:
    """Semicolon CSV: Datum;Zeitzone;von;bis;...;<value columns>. Returns rows
    with a UTC 'ts' (start of the quarter hour) plus the raw columns parsed as
    floats where possible.

    The Hochrechnung endpoints use a second layout (live 10.11.2026):
    Datum;von;Zeitzone von;bis;Zeitzone bis;... with ISO dates (2026-11-10)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    header = [h.strip() for h in lines[0].split(";")]
    idx = {h.lower(): i for i, h in enumerate(header)}
    for need in ("datum", "von"):
        if need not in idx:
            raise ValueError(f"netztransparenz CSV without column {need!r}")
    out = []
    for ln in lines[1:]:
        cells = [c.strip() for c in ln.split(";")]
        if len(cells) < len(header):
            cells += [""] * (len(header) - len(cells))
        raw_day = cells[idx["datum"]]
        day = datetime.strptime(raw_day, "%Y-%m-%d" if raw_day[:4].isdigit() else "%d.%m.%Y")
        hh, mm = (int(x) for x in cells[idx["von"]].split(":")[:2])
        tz_col = "zeitzone" if "zeitzone" in idx else "zeitzone von" if "zeitzone von" in idx else None
        tz = cells[idx[tz_col]].upper() if tz_col else "UTC"
        if tz not in _OFFSETS:
            raise ValueError(f"netztransparenz: unknown time zone {tz!r}")
        ts = datetime(day.year, day.month, day.day, hh, mm, tzinfo=UTC) - timedelta(hours=_OFFSETS[tz])
        row: dict[str, Any] = {"ts": ts}
        for h, i in idx.items():
            if h in ("datum", "zeitzone", "zeitzone von", "zeitzone bis", "von", "bis"):
                continue
            row[h] = _num(cells[i]) if h not in ("datenkategorie", "datentyp", "einheit") else cells[i]
        out.append(row)
    return out


def _column(rows: list[dict[str, Any]], *names: str) -> dict[datetime, float]:
    for name in names:
        key = name.lower()
        series = {r["ts"]: r[key] for r in rows if r.get(key) is not None}
        if series:
            return series
    return {}


RZ_COLUMNS = ("50Hertz", "Amprion", "TenneT TSO", "TransnetBW")


def _rows(session: requests.Session, path: str, start: datetime, end: datetime, diag: dict) -> list[dict[str, Any]]:
    try:
        return [r for r in parse_csv(_get(session, path, start, end, diag)) if start <= r["ts"] < end]
    except LookupError:
        return []


def fetch_block(start: datetime, end: datetime, include_rz: bool = False, quality_assured: bool = False) -> dict[str, Any]:
    """NRV-Saldo, activated aFRR/mFRR and the reBAP for the German control block.

    Two stages per series: 'Betrieblich' (operational, every 15 min, a few
    minutes after the MTU) and 'Qualitaetsgesichert' (settled, published in
    batches about two weeks later). With quality_assured the settled values
    replace the operational ones per MTU, and the settled reBAP is loaded;
    result['quality'][series] says 'final', 'operational' or 'mixed'. For
    days younger than the settlement there is nothing to ask for, so callers
    pass quality_assured only for older days.

    include_rz additionally loads the RZ-Saldo per control area (MW, > 0 =
    short), used only by the ENTSO-E fallback. It is optional and reported
    separately: its status never changes the state of the core series.

    xb_up / xb_down: aFRR exchanged across borders through PICASSO and IGCC
    ("SRL-Optimierung"); xm_up / xm_down: mFRR through MARI ("MRL-Optimierung").
    up - down > 0 is German need covered from abroad, in the sign of the
    NRV-Saldo. NRV-Saldo - aFRR - mFRR - both leaves a median 43 MW
    (05.10.-04.12.2026; without them 204 MW). Optional like the RZ-Saldo.
    """
    session = requests.Session()
    result: dict[str, Any] = {"status": {}, "diag": {}, "quality": {}, "nrv": {}, "afrr_up": {}, "afrr_down": {}, "mfrr_up": {},
                              "mfrr_down": {}, "xb_up": {}, "xb_down": {}, "xb_status": "no_data",
                              "xm_up": {}, "xm_down": {}, "xm_status": "no_data",
                              "rz": {}, "rz_status": "not_requested", "aep": {}, "aep_status": "no_data",
                              "rebap_short": {}, "rebap_long": {}, "rebap_status": "not_requested"}
    jobs = {"nrv": "NrvSaldo/NRVSaldo", "afrr": "NrvSaldo/AktivierteSRL", "mfrr": "NrvSaldo/AktivierteMRL",
            "xb": "NrvSaldo/SRLOptimierung", "xm": "NrvSaldo/MRLOptimierung"}
    if include_rz:
        jobs["rz"] = "NrvSaldo/RZSaldo"

    def extract(name: str, rows: list[dict[str, Any]]) -> dict[str, dict]:
        if name == "nrv":
            return {"nrv": _column(rows, "Deutschland", "NRV-Saldo")}
        if name == "rz":
            return {"rz": {col: _column(rows, col) for col in RZ_COLUMNS}}
        return {f"{name}_up": {t: abs(v) for t, v in _column(rows, "Deutschland (Positiv)").items()},
                f"{name}_down": {t: abs(v) for t, v in _column(rows, "Deutschland (Negativ)").items()}}

    for name, base in jobs.items():
        diag: dict[str, Any] = {}
        result["diag"][name] = diag
        try:
            settled: dict[str, dict] = {}
            if quality_assured and name != "rz":
                try:
                    settled = extract(name, _rows(session, f"{base}/Qualitaetsgesichert", start, end, diag))
                except Exception as e:  # the operational values still stand
                    diag["qa_error"] = str(e)[:200]
                    LOG.warning("netztransparenz %s qualitaetsgesichert: %s: %s", name, type(e).__name__, diag["qa_error"])
            try:
                operational = extract(name, _rows(session, f"{base}/Betrieblich", start, end, diag))
            except Exception:
                if not any(settled.values()):
                    raise
                operational = extract(name, [])  # settled values alone cover the day
            for key, series in operational.items():
                if name == "rz":
                    result[key] = series
                    continue
                qa = settled.get(key) or {}
                result[key] = {**series, **qa}
            if name == "rz":
                ok = any(result["rz"].values())
            else:
                keys = list(operational)
                points = set().union(*(result[k].keys() for k in keys))
                qa_points = set().union(*((settled.get(k) or {}).keys() for k in keys))
                ok = bool(points)
                result["quality"][name] = ("final" if points <= qa_points else "mixed" if qa_points & points else "operational") if ok else None
                diag["points"], diag["settled_points"] = len(points), len(qa_points & points)
            if not ok:
                raise LookupError("no rows")
            result["status"][name] = "ok"
        except LookupError:
            result["status"][name] = "no_data"
        except (ValueError, KeyError) as e:
            result["status"][name] = "parse_error"
            diag["error"] = str(e)[:200]
            LOG.warning("netztransparenz %s: parse error: %s", name, diag["error"])
        except Exception as e:
            result["status"][name] = "error"
            diag["error"] = str(e)[:200]
            LOG.warning("netztransparenz %s: %s: %s", name, type(e).__name__, diag["error"])
    # The optional RZ-Saldo must not turn the core NTP source "partial".
    if "rz" in result["status"]:
        result["rz_status"] = result["status"].pop("rz")
    for opt in ("xb", "xm"):   # optional, like the RZ-Saldo
        result[f"{opt}_status"] = result["status"].pop(opt, "no_data")
        result["quality"].pop(opt, None)
    # AEP-Schätzer: the TSOs' estimate of the reBAP until it is settled
    # (EUR/MWh). ENTSO-E A85 republishes it 1:1 (checked 27./28.09. and
    # 30.11.2026: max. 0.005 EUR/MWh = rounding), later. Optional.
    diag = {}
    result["diag"]["aep"] = diag
    try:
        result["aep"] = _column(_rows(session, "NrvSaldo/AepSchaetzer/Betrieblich", start, end, diag), "AEP-Schätzer", "AEP-Schaetzer")
        result["aep_status"] = "ok" if result["aep"] else "no_data"
    except Exception as e:  # never break the core NTP block
        result["aep_status"] = "error"
        diag["error"] = str(e)[:200]
        LOG.warning("netztransparenz aep: %s: %s", type(e).__name__, diag["error"])
    # Settled reBAP: one price per MTU in 2026 (both columns equal in all
    # 30,716 MTUs 01.01.-18.11.2026); kept apart in case that ever changes.
    if quality_assured:
        diag = {}
        result["diag"]["rebap"] = diag
        try:
            rows = _rows(session, "NrvSaldo/reBAP/Qualitaetsgesichert", start, end, diag)
            result["rebap_short"] = _column(rows, "reBAP unterdeckt")
            result["rebap_long"] = _column(rows, "reBAP ueberdeckt", "reBAP überdeckt")
            result["rebap_status"] = "ok" if result["rebap_short"] or result["rebap_long"] else "no_data"
        except Exception as e:
            result["rebap_status"] = "error"
            diag["error"] = str(e)[:200]
            LOG.warning("netztransparenz rebap: %s: %s", type(e).__name__, diag["error"])
    return result


HOCHRECHNUNG_COLUMNS = {"50HERTZ": "50Hertz (MW)", "AMPRION": "Amprion (MW)", "TENNET_DE": "TenneT TSO (MW)", "TRANSNETBW": "TransnetBW (MW)"}


def fetch_hochrechnung(product: str, start: datetime, end: datetime) -> dict[str, dict[datetime, float]]:
    """15-min 'Hochrechnung' (MW) per control area; product = 'Solar' or 'Wind'.

    NOT total generation: only the EEG volumes the TSOs market themselves.
    Live 20.10.-09.11.2026 against ENTSO-E A75 per control area: solar is
    26-68 % of the area's total (ENTSO-E / Hochrechnung 1.5-3.9 in the median;
    Amprion 1.48-1.68 over 21 days; r > 0.996 per MTU), wind about 1 %. Useful only as
    a real-time shape for an area whose ENTSO-E solar is missing (gapfill).
    Raises LookupError without data; other errors propagate."""
    rows = [r for r in parse_csv(_get(requests.Session(), f"hochrechnung/{product}", start, end)) if start <= r["ts"] < end]
    return {area: _column(rows, column) for area, column in HOCHRECHNUNG_COLUMNS.items()}
