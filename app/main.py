from __future__ import annotations

import asyncio
import base64
import hmac
import io
import json
import logging
import math
import os
import re
import statistics
import threading
import time
import zipfile
import zlib
from collections import deque
from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor, as_completed, wait as wait_futures
from datetime import date as Date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from app import gapfill, ntp
from app.quality import classify_notice, outage_breakdown, panel_quality
from app.revisions import ForecastHistory

VERSION = "5.13.0"
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR.parent / ".env")

# Upstream failures are turned into per-source states for the UI. Without a log
# line they are invisible in production, so every swallowed exception is logged
# once (API key masked) through this logger.
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
LOG = logging.getLogger("de_power_desk")


class SecretMaskFilter(logging.Filter):
    """Masks credentials in EVERY record reaching the root handlers.

    urllib3 logs retries with the full request URL - including
    ?securityToken=<ENTSO-E key> - so masking only our own messages is not
    enough. Handler-level filters also see records propagated from libraries.
    """
    def filter(self, record: logging.LogRecord) -> bool:
        secrets = [v for v in (os.getenv("ENTSOE_API_KEY", "").strip(), os.getenv("NTP_CLIENT_SECRET", "").strip()) if len(v) >= 8]
        if not secrets:
            return True
        message = record.getMessage()
        masked = re.sub(r"(securityToken=)[^&\s'\"]+", r"\1***", message)
        for secret in secrets:
            masked = masked.replace(secret, "***")
        if masked != message:
            record.msg, record.args = masked, None
        return True


for _handler in logging.getLogger().handlers:
    _handler.addFilter(SecretMaskFilter())

BERLIN = ZoneInfo("Europe/Berlin")
UTC = timezone.utc
ENDPOINT = os.getenv("ENTSOE_ENDPOINT_URL", "https://web-api.tp.entsoe.eu/api")
API_KEY = os.getenv("ENTSOE_API_KEY", "").strip()
HTTP_TIMEOUT = int(os.getenv("ENTSOE_HTTP_TIMEOUT", "35"))
REFRESH_SECONDS = int(os.getenv("ENTSOE_REFRESH_SECONDS", "300"))
CACHE_SECONDS = int(os.getenv("ENTSOE_CACHE_SECONDS", "240"))
CACHE_MAX_ENTRIES = max(32, min(2048, int(os.getenv("ENTSOE_CACHE_MAX_ENTRIES", "512"))))
UPSTREAM_MAX_REQUESTS_PER_MINUTE = max(30, min(380, int(os.getenv("ENTSOE_MAX_REQUESTS_PER_MINUTE", "300"))))
DASHBOARD_USERNAME = os.getenv("DASHBOARD_USERNAME", "").strip()
DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "")
AUTH_ENABLED = bool(DASHBOARD_USERNAME and DASHBOARD_PASSWORD)
# Set DASHBOARD_PUBLIC_OK=true to run deliberately without login and hide the UI warning.
PUBLIC_OK = os.getenv("DASHBOARD_PUBLIC_OK", "").strip().lower() in ("1", "true", "yes")

AREAS = {
    "DE": "10Y1001A1001A83F",
    "DE_LU": "10Y1001A1001A82H",
    "AT": "10YAT-APG------L",
    "BE": "10YBE----------2",
    "CH": "10YCH-SWISSGRIDZ",
    "CZ": "10YCZ-CEPS-----N",
    "DK_1": "10YDK-1--------W",
    "DK_2": "10YDK-2--------M",
    "FR": "10YFR-RTE------C",
    "NL": "10YNL----------L",
    "NO_2": "10YNO-2--------T",
    "PL": "10YPL-AREA-----S",
    "SE_4": "10Y1001A1001A47J",
    # German control areas, useful for balancing
    "50HERTZ": "10YDE-VE-------2",
    "AMPRION": "10YDE-RWENET---I",
    "TENNET_DE": "10YDE-EON------1",
    "TRANSNETBW": "10YDE-ENBW-----N",
}

PSR = {"B16": "Solar", "B18": "Wind Offshore", "B19": "Wind Onshore"}
PSR_NAMES = {
    "B01": "Biomass", "B02": "Lignite", "B03": "Coal gas", "B04": "Gas", "B05": "Hard coal", "B06": "Oil",
    "B07": "Oil shale", "B08": "Peat", "B09": "Geothermal", "B10": "Pumped storage", "B11": "Run-of-river",
    "B12": "Hydro reservoir", "B13": "Marine", "B14": "Nuclear", "B15": "Other RES", "B16": "Solar",
    "B17": "Waste", "B18": "Wind offshore", "B19": "Wind onshore", "B20": "Other", "B25": "Battery",
}
ALL_NEIGHBORS = ["FR", "NL", "BE", "DK_1", "DK_2", "AT", "CH", "CZ", "PL", "SE_4", "NO_2"]
DEFAULT_NEIGHBORS = list(ALL_NEIGHBORS)
BALANCING_AREAS = ["50HERTZ", "AMPRION", "TENNET_DE", "TRANSNETBW"]

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "entsoe-desk/5.9 (+desk dashboard)"})
# The UI loads all panels at once (up to ~50 concurrent upstream calls: borders 12,
# outages 8, balancing 2x8 + 4 ...); the default pool of 10 made
# urllib3 discard and re-handshake connections under load.
SESSION.mount("https://", HTTPAdapter(pool_connections=4, pool_maxsize=64, max_retries=Retry(
    total=2, connect=2, read=2, status=2, backoff_factor=0.35,
    status_forcelist=(429, 500, 502, 503, 504), allowed_methods=frozenset({"GET"}),
    respect_retry_after_header=True, raise_on_status=False,
)))


class TTLCache:
    """TTL cache that can also hand out an expired value (stale-while-revalidate).

    Expired entries are kept for STALE_KEEP seconds after expiry, so that the
    background refresher's panels can be served instantly while a new version
    is being fetched. get() still only returns fresh values.
    """
    STALE_KEEP = 3600.0

    def __init__(self, max_entries: int = 256) -> None:
        self._d: dict[str, tuple[float, float, Any]] = {}  # key -> (expires, stored, value)
        self._lock = threading.Lock()
        self._max_entries = max_entries

    def _purge_expired(self, now: float) -> None:
        for key, (expires, _, _) in list(self._d.items()):
            if now >= expires + self.STALE_KEEP:
                self._d.pop(key, None)

    def get(self, key: str) -> Any | None:
        with self._lock:
            item = self._d.get(key)
            if not item or time.time() >= item[0]:
                return None
            return item[2]

    def get_stale(self, key: str, max_age: float) -> Any | None:
        """Value stored at most max_age seconds ago, expired or not."""
        with self._lock:
            item = self._d.get(key)
            if not item or time.time() - item[1] > max_age:
                return None
            return item[2]

    def stored_at(self, key: str) -> float | None:
        with self._lock:
            item = self._d.get(key)
            return item[1] if item else None

    def set(self, key: str, value: Any, ttl: int, stored: float | None = None) -> Any:
        """stored: keep the original build time when a previous value is restored."""
        with self._lock:
            now = time.time()
            self._purge_expired(now)
            if key not in self._d and len(self._d) >= self._max_entries:
                # Evict the entry that expires first, single documents before
                # panels. The cache is a protection against upstream fan-out,
                # not a historical database.
                oldest = min(self._d, key=lambda k: (not k.startswith("part:"), self._d[k][0]))
                self._d.pop(oldest, None)
            self._d[key] = (now + ttl, now if stored is None else stored, value)
        return value

    def values(self, prefix: str) -> list[Any]:
        """Unexpired values whose key starts with prefix."""
        now = time.time()
        with self._lock:
            return [v for k, (expires, _, v) in self._d.items() if k.startswith(prefix) and now < expires]

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


CACHE = TTLCache(CACHE_MAX_ENTRIES)
CACHE_LOCKS: dict[str, list[Any]] = {}  # key -> [Lock, refcount]
CACHE_LOCKS_GUARD = threading.Lock()


class SlidingWindowLimiter:
    """Process-local guardrail for the public dashboard's ENTSO-E fan-out."""
    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self, max_wait: float = 5.0, reserve: int = 0) -> None:
        """reserve: this many requests per minute are left for others."""
        deadline = time.monotonic() + max_wait
        while True:
            now = time.monotonic()
            with self._lock:
                while self._hits and now - self._hits[0] >= self.window:
                    self._hits.popleft()
                if len(self._hits) < self.limit - reserve:
                    self._hits.append(now)
                    return
                wait_for = max(0.05, self.window - (now - self._hits[0])) if self._hits else 0.05
            if now + wait_for > deadline:
                raise RuntimeError("ENTSO-E upstream request budget temporarily exhausted; retry shortly")
            time.sleep(min(wait_for, 0.5))


UPSTREAM_LIMITER = SlidingWindowLimiter(UPSTREAM_MAX_REQUESTS_PER_MINUTE)


def local_name(tag: str) -> str:
    return tag.split("}")[-1].lower()


def text_of(elem: ET.Element, *names: str) -> str | None:
    wanted = {n.lower() for n in names}
    for node in elem.iter():
        if local_name(node.tag) in wanted and node.text:
            return node.text.strip()
    return None


def elements(elem: ET.Element, name: str):
    target = name.lower()
    for node in elem.iter():
        if local_name(node.tag) == target:
            yield node


def parse_iso_duration(value: str | None) -> timedelta:
    """Fixed ISO 8601 durations only; never silently reinterpret an unknown unit."""
    match = re.fullmatch(r"P(?:(\d+(?:\.\d+)?)D)?(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?)?", (value or "").upper())
    if not match or not any(match.groups()):
        raise ValueError(f"Unsupported resolution: {value!r}")
    days, hours, minutes, seconds = (float(x or 0) for x in match.groups())
    step = timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
    if step <= timedelta(0):
        raise ValueError("Resolution must be positive")
    return step


def parse_dt(value: str) -> datetime:
    v = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def xml_documents(content: bytes) -> list[bytes]:
    if content[:2] == b"PK":
        out: list[bytes] = []
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            for name in zf.namelist():
                if name.lower().endswith(".xml"):
                    out.append(zf.read(name))
        return out
    return [content]


def mask_secret(text: str) -> str:
    """Never let the ENTSO-E token reach logs or HTTP responses."""
    return text.replace(API_KEY, "***") if API_KEY else text


def log_upstream(context: str, exc: BaseException, level: int = logging.WARNING) -> None:
    LOG.log(level, "%s: %s: %s", context, type(exc).__name__, mask_secret(str(exc))[:300])


def safe_error_text(content: bytes) -> str:
    try:
        root = ET.fromstring(content)
        for node in root.iter():
            if local_name(node.tag) == "text" and node.text:
                return node.text.strip()
    except Exception:
        pass
    return content[:500].decode("utf-8", "ignore").strip()


def day_bounds(day: str | None) -> tuple[datetime, datetime, Date]:
    d = Date.fromisoformat(day) if day else datetime.now(BERLIN).date()
    start = datetime(d.year, d.month, d.day, tzinfo=BERLIN)
    end = start + timedelta(days=1)
    return start.astimezone(UTC), end.astimezone(UTC), d


# Actuals come 10 to 40 minutes after the quarter hour. A panel that starts at
# 00:00 is therefore empty in the first half hour of the day, and the evening is
# gone in the middle of a night shift. So today's panels are built from 18:00 the
# evening before (tiles, changes and 1 h means simply run on), and the charts
# show that evening until 06:00.
EVENING = timedelta(hours=6)
SHOW_EVENING_UNTIL = timedelta(hours=6)
WARM_UP = timedelta(minutes=15)       # the next day's panels are built this long before midnight


def is_live(d: Date, now: datetime | None = None) -> bool:
    """Today, and tomorrow during the last minutes before midnight."""
    midnight, end, _ = day_bounds(d.isoformat())
    return midnight - WARM_UP <= (now or datetime.now(UTC)) < end


def window_start(d: Date, now: datetime | None = None) -> datetime:
    """First quarter hour that is fetched for a day's panel."""
    midnight = day_bounds(d.isoformat())[0]
    return midnight - EVENING if is_live(d, now) else midnight


def shown_from(d: Date, now: datetime | None = None) -> datetime:
    """First quarter hour the charts show."""
    midnight = day_bounds(d.isoformat())[0]
    night = midnight - WARM_UP <= (now or datetime.now(UTC)) < midnight + SHOW_EVENING_UNTIL
    return midnight - EVENING if night else midnight


def since(s: dict[datetime, float], t0: datetime) -> dict[datetime, float]:
    return {t: v for t, v in s.items() if t >= t0}


def show_window(payload: dict[str, Any], d: Date) -> dict[str, Any]:
    """Cuts a finished panel to what the charts show and says where that starts."""
    t0 = shown_from(d)
    cut = lambda points: [p for p in points if parse_dt(p["t"]) >= t0]
    payload["from"] = t0.astimezone(BERLIN).isoformat()
    payload["series"] = {name: cut(points) for name, points in payload["series"].items()}
    for border in (payload.get("borders") or {}).values():
        for metric in ("physical", "scheduled", "total"):
            if metric in border:
                border[metric] = cut(border[metric])
    return payload


def entsoe_request(params: dict[str, Any], start: datetime, end: datetime) -> bytes:
    if not API_KEY:
        raise RuntimeError("ENTSOE_API_KEY fehlt. Lege ihn in .env ab.")
    payload = dict(params)
    payload.update(
        {
            "securityToken": API_KEY,
            "periodStart": start.astimezone(UTC).strftime("%Y%m%d%H%M"),
            "periodEnd": end.astimezone(UTC).strftime("%Y%m%d%H%M"),
        }
    )
    # The public UI can generate many fan-out calls. Keep a margin below the
    # Transparency Platform's published per-IP request ceiling and fail cleanly
    # instead of letting arbitrary visitors hammer the upstream service.
    # A past day takes about 120 calls: someone clicking through days waits,
    # so that today's panels always get their answers.
    today = start <= datetime.now(UTC) < end
    UPSTREAM_LIMITER.acquire(**({} if today else {"max_wait": 60.0, "reserve": UPSTREAM_MAX_REQUESTS_PER_MINUTE // 3}))
    try:
        r = SESSION.get(ENDPOINT, params=payload, timeout=HTTP_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f"ENTSO-E Netzwerkfehler: {type(e).__name__}") from None
    if r.content[:2] != b"PK" and b"No matching data found" in r.content:
        raise LookupError("No matching data found")
    if r.status_code >= 400:
        msg = safe_error_text(r.content) or f"HTTP {r.status_code}"
        msg = msg.replace(API_KEY, "***")
        raise RuntimeError(f"ENTSO-E API: {msg}")
    # ENTSO-E can return HTTP 200 for a no-data acknowledgement. ZIP endpoints
    # start with PK; XML/text responses can be checked cheaply without parsing.
    if r.content[:2] != b"PK" and b"No matching data found" in r.content:
        raise LookupError("No matching data found")
    if r.content[:2] != b"PK":
        root = ET.fromstring(r.content)
        if local_name(root.tag) == "acknowledgement_marketdocument":
            raise RuntimeError("ENTSO-E acknowledgement: " + safe_error_text(r.content).replace(API_KEY, "***"))
    return r.content


FIXED_DOC_SECONDS = int(os.getenv("FIXED_DOC_SECONDS", "3600"))
FIXED_KEEP_SECONDS = 24 * 3600        # a document that covers the day stays right all day
STALE_MAX_SECONDS = int(os.getenv("STALE_MAX_SECONDS", "1800"))
FORECAST_KEEP_SECONDS = 2 * 3600      # latest forecast (A18): two hours old still beats the 08:00 one
NO_DATA = object()                    # ENTSO-E answered "No matching data found"
# Panel (= refresher job) a document belongs to.
PART_SCOPE = {"A75": "renewables", "A69": "renewables", "A65": "load", "A11": "borders", "A09": "borders",
              "A77": "outages", "A80": "outages"}
# A kept part is marked on the page once it is older than its normal rhythm explains.
KEPT_SHOW_AFTER = {"renewables": 180, "load": 180, "borders": 300, "outages": 900}


class Parts:
    """Every ENTSO-E answer a panel is made of, with the time it was last good.

    A panel needs up to 66 answers and ENTSO-E drops single ones (21.12.2026:
    gateway connectTimeout, a few per hour to a few per minute). One dropped
    answer used to discard the whole panel (borders every 4-10 min instead of
    2, outages up to 31 min old) or to blank the latest forecast for a minute.
    Now a failed part keeps its last good answer, only that part is asked again
    after 10-40 s (BackgroundRefresher), and the panel says how old it is.

    A request that fails in the end takes 20-30 s to do so, and the panel used to
    wait for it. The refresher now sets a deadline per run: a part that has a
    last answer and is not there by then stays as it was, its request goes on,
    and the panel is rebuilt once the answer has come.

    Kept for the running day only; the entries live in CACHE. After `keep`
    seconds without a good answer the part counts as missing."""

    WORKERS = 12   # requests at a time per panel

    def __init__(self) -> None:
        self.reuse_since: dict[str, float] = {}   # scope -> only parts older than this are asked again (retry run)
        self.deadline: dict[str, float] = {}      # scope -> time.monotonic() until which this run waits
        self._pools: dict[str, ThreadPoolExecutor] = {}
        self._inflight: dict[str, Any] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _prefix(scope: str, start: datetime) -> str:
        return f"part:{scope}:{start.isoformat()}:"

    def get(self, scope: str, part: str, start: datetime, end: datetime, fetch, *, ttl=0, keep: int = STALE_MAX_SECONDS,
            ok=None, sticky: bool = True) -> Any:
        """fetch() or, if it fails, the last good value.

        ttl: seconds (or a function of the value) a good value is reused without asking.
        ok(value): False marks a returned value as failed (outage pages report errors in their result).
        sticky: a part that was there cannot be gone, so "no data" after a good value counts as a failure."""
        key = self._prefix(scope, start) + part
        now = time.time()
        live = start <= datetime.fromtimestamp(now, UTC) < end
        entry = CACHE.get(key)
        if entry and entry["ok_at"] is not None:
            since = self.reuse_since.get(scope) if live else None
            if now < entry["fresh_until"] or (since is not None and entry["failed_at"] is None and entry["ok_at"] >= since):
                return self._value(entry)
        def ask() -> Any:
            return self._ask(key, part, entry, fetch, ttl, keep, ok, sticky, live)

        until = self.deadline.get(scope)
        if until is None or not live or not entry or entry["ok_at"] is None:
            return ask()
        with self._lock:
            request = self._inflight.get(key)
            if request is None:
                pool = self._pools.get(scope) or self._pools.setdefault(scope, ThreadPoolExecutor(self.WORKERS, f"entsoe-{scope}"))
                request = self._inflight[key] = pool.submit(ask)
                request.add_done_callback(lambda _: self._inflight.pop(key, None))
        done, _ = wait_futures([request], timeout=max(0.0, until - time.monotonic()))
        return request.result() if done else self._value(entry)

    def _ask(self, key: str, part: str, entry: dict[str, Any] | None, fetch, ttl, keep: int, ok, sticky: bool, live: bool) -> Any:
        try:
            value = fetch()
            failure = None if ok is None or ok(value) else "error"
        except LookupError:
            value = NO_DATA
            failure = "no_data" if sticky and entry and entry["ok_at"] is not None and entry["value"] is not NO_DATA else None
        except Exception as e:
            value, failure = e, "error"
        now = time.time()
        if failure is None:
            fresh = 0 if value is NO_DATA else ttl(value) if callable(ttl) else ttl
            entry = {"part": part, "value": value, "ok_at": now, "fresh_until": now + fresh, "failed_at": None, "why": None,
                     "final": callable(ttl) and fresh > 0}
            hold = max(keep, fresh) if live else fresh
            if hold > 0:
                CACHE.set(key, entry, hold)
            return self._value(entry)
        if live and entry and entry["ok_at"] is not None:
            entry.update(failed_at=now, why=failure)
            return self._value(entry)
        if live:
            CACHE.set(key, {"part": part, "value": None, "ok_at": None, "fresh_until": 0.0, "failed_at": now, "why": failure, "final": False}, 300)
        if isinstance(value, Exception):
            raise value
        return value

    @staticmethod
    def _value(entry: dict[str, Any]) -> Any:
        if entry["value"] is NO_DATA:
            raise LookupError("No matching data found")
        return entry["value"]

    def pending(self, scope: str, start: datetime) -> bool:
        """Requests of this panel that are still running after its last build."""
        prefix = self._prefix(scope, start)
        return any(k.startswith(prefix) for k in list(self._inflight))

    def close(self) -> None:
        with self._lock:
            pools, self._pools = list(self._pools.values()), {}
        for pool in pools:
            pool.shutdown(wait=False, cancel_futures=True)

    def failing(self, scope: str, start: datetime) -> list[str]:
        """Parts without an answer in their last attempt ("no data" is an answer: not worth a quick retry)."""
        return sorted(e["part"] for e in CACHE.values(self._prefix(scope, start)) if e["failed_at"] is not None and e["why"] == "error")

    def kept(self, scope: str, start: datetime) -> list[dict[str, Any]]:
        """What the page has to mark: parts shown with an older answer (since = its time) or missing (since = None).
        Documents that no longer change are right at any age and stay unmarked."""
        now, out = time.time(), []
        for e in CACHE.values(self._prefix(scope, start)):
            if e["failed_at"] is None or e["final"] or (e["ok_at"] is not None and now - e["ok_at"] < KEPT_SHOW_AFTER.get(scope, 180)):
                continue
            out.append({"part": e["part"], "why": e["why"],
                        "since": datetime.fromtimestamp(e["ok_at"], BERLIN).isoformat(timespec="seconds") if e["ok_at"] is not None else None})
        return sorted(out, key=lambda x: x["part"])


PARTS = Parts()


def part_name(params: dict[str, Any]) -> tuple[str, str]:
    """(panel, readable name) of an ENTSO-E document: A69/A18, A11|FR>DE_LU, A09/A05|DE_LU>FR."""
    doc = params["documentType"]
    kind = params.get("processType") or params.get("contract_MarketAgreement.Type")
    name = f"{doc}/{kind}" if kind else doc
    if "out_Domain" in params:
        code = {eic: area for area, eic in AREAS.items()}
        name += f"|{code.get(params['out_Domain'], params['out_Domain'])}>{code.get(params['in_Domain'], params['in_Domain'])}"
    return PART_SCOPE.get(doc, doc), name


def covers_day(content: bytes, start: datetime, end: datetime) -> bool:
    """True when every time series of the document runs from start to end."""
    ends: dict[tuple, datetime] = {}
    first: dict[tuple, datetime] = {}
    for r in parse_timeseries(content):
        k = (r.get("psr"), r.get("business"), r.get("in_domain"), r.get("out_domain"), r.get("direction"))
        stop = r["ts"] + parse_iso_duration(r.get("resolution"))
        ends[k] = max(ends.get(k, stop), stop)
        first[k] = min(first.get(k, r["ts"]), r["ts"])
    return bool(ends) and all(v >= end for v in ends.values()) and all(v <= start for v in first.values())


def entsoe_live(params: dict[str, Any], start: datetime, end: datetime, ttl=0, keep: int = STALE_MAX_SECONDS) -> bytes:
    """A document that moves during the day (actuals, latest forecast, physical
    flows): asked every run; if ENTSO-E does not answer, its last good version."""
    scope, part = part_name(params)
    return PARTS.get(scope, part, start, end, lambda: entsoe_request(params, start, end), ttl=ttl, keep=keep)


def entsoe_fixed(params: dict[str, Any], start: datetime, end: datetime) -> bytes:
    """ENTSO-E documents that no longer change once the whole day is out: the
    day-ahead forecasts (A69 A01, A65 A01, fixed since the evening before),
    the intraday forecast (A40, from 11:00) and the day-ahead schedules (A09 A01).
    Once a document covers the whole day it is reused for FIXED_DOC_SECONDS
    (1 h; a rare late correction still arrives within the hour) instead of being
    fetched again every 2 or 5 minutes. Until then it is fetched every time.
    Wind and solar forecasts only count as out once all three technologies are in."""
    def whole(content: bytes) -> bool:
        return covers_day(content, start, end) and (
            params["documentType"] != "A69" or {r.get("psr") for r in parse_timeseries(content)} >= set(PSR))
    return entsoe_live(params, start, end, keep=FIXED_KEEP_SECONDS, ttl=lambda content: FIXED_DOC_SECONDS if whole(content) else 0)


TOTAL_SCHEDULE_SECONDS = int(os.getenv("REFRESH_TOTAL_SCHEDULE_SECONDS", "180"))


def parse_timeseries(content: bytes) -> list[dict[str, Any]]:
    """Parse common ENTSO-E point time series, including R3 A03 block curves.

    Since the R3 migrations many datasets use curveType A03: omitted positions
    mean "repeat the previous value". Treating those positions as missing makes
    current data look artificially jumpy, especially cross-border flows.
    """
    rows: list[dict[str, Any]] = []
    for doc in xml_documents(content):
        try:
            root = ET.fromstring(doc)
        except ET.ParseError as exc:
            raise ValueError("Malformed ENTSO-E XML") from exc
        doc_created = text_of(root, "createdDateTime", "createddatetime")
        revision = text_of(root, "revisionNumber", "revisionnumber")
        # Document-level docStatus (A01 intermediate, A02 final, X01 estimated).
        # Only direct children of the root: TimeSeries may carry their own status.
        doc_status = next((text_of(n, "value") for n in root if local_name(n.tag) == "docstatus"), None)
        for ts in elements(root, "timeseries"):
            psr_type = text_of(ts, "psrType", "psrtype")
            business_type = text_of(ts, "businessType", "businesstype")
            flow_direction = text_of(ts, "flowDirection.direction", "flowdirection.direction")
            curve_type = text_of(ts, "curveType", "curvetype")
            unit = text_of(ts, "quantity_Measure_Unit.name", "quantity_measure_unit.name")
            in_domain = text_of(ts, "in_Domain.mRID", "in_domain.mrid", "inBiddingZone_Domain.mRID", "inbiddingzone_domain.mrid")
            out_domain = text_of(ts, "out_Domain.mRID", "out_domain.mrid", "outBiddingZone_Domain.mRID", "outbiddingzone_domain.mrid")
            is_consumption = any(local_name(n.tag) == "outbiddingzone_domain.mrid" for n in ts.iter())
            for period in [n for n in ts.iter() if local_name(n.tag) == "period"]:
                start_txt = text_of(period, "start", "timeInterval.start", "timeinterval.start")
                end_txt = text_of(period, "end", "timeInterval.end", "timeinterval.end")
                resolution_txt = text_of(period, "resolution")
                if not start_txt:
                    continue
                pstart = parse_dt(start_txt)
                pend = parse_dt(end_txt) if end_txt else None
                step = parse_iso_duration(resolution_txt)
                parsed_points: list[tuple[int, float, str | None]] = []
                for point in [n for n in period.iter() if local_name(n.tag) == "point"]:
                    pos_txt = text_of(point, "position")
                    value_txt = text_of(
                        point,
                        "quantity",
                        "price.amount",
                        "imbalance_Price.amount",
                        "imbalance_price.amount",
                        "activation_Price.amount",
                        "activation_price.amount",
                    )
                    if not pos_txt or value_txt is None:
                        continue
                    try:
                        pos = int(pos_txt)
                        value = float(value_txt)
                        if pos < 1 or not math.isfinite(value):
                            raise ValueError("Invalid point")
                    except ValueError:
                        continue
                    category = text_of(point, "imbalance_Price.category", "imbalance_price.category", "price.category")
                    parsed_points.append((pos, value, category))
                parsed_points.sort(key=lambda x: x[0])
                for idx, (pos, value, category) in enumerate(parsed_points):
                    repeat = 1
                    if curve_type == "A03":
                        if idx + 1 < len(parsed_points):
                            repeat = max(1, parsed_points[idx + 1][0] - pos)
                        elif pend:
                            repeat = max(1, int((pend - (pstart + (pos - 1) * step)) / step))
                    for offset in range(repeat):
                        ts_utc = pstart + (pos - 1 + offset) * step
                        if pend and ts_utc >= pend:
                            break
                        rows.append({
                            "ts": ts_utc.astimezone(UTC), "value": value, "psr": psr_type,
                            "business": business_type, "direction": flow_direction, "category": category,
                            "in_domain": in_domain, "out_domain": out_domain, "resolution": resolution_txt,
                            "curve_type": curve_type, "created": doc_created, "revision": revision,
                            "consumption": is_consumption, "unit": unit, "doc_status": doc_status,
                        })
    return rows

def _row_rank(r: dict[str, Any]) -> tuple[int, datetime]:
    try:
        rev = int(r.get("revision") or 0)
    except (TypeError, ValueError):
        rev = 0
    try:
        created = parse_dt(r.get("created")) if r.get("created") else datetime.min.replace(tzinfo=UTC)
    except Exception:
        created = datetime.min.replace(tzinfo=UTC)
    return rev, created


def series(rows: list[dict[str, Any]], psr: str | None = None, consumption: bool | None = None) -> dict[datetime, float]:
    chosen: dict[datetime, tuple[tuple[int, datetime], float]] = {}
    for r in rows:
        if psr and r.get("psr") != psr:
            continue
        if consumption is not None and bool(r.get("consumption")) != consumption:
            continue
        rank = _row_rank(r)
        t = r["ts"]
        if t not in chosen or rank >= chosen[t][0]:
            chosen[t] = (rank, float(r["value"]))
    return {t: rv[1] for t, rv in chosen.items()}


def flow_series(rows: list[dict[str, Any]]) -> dict[datetime, float]:
    return series(rows)

def as_points(s: dict[datetime, float]) -> list[dict[str, Any]]:
    return [{"t": k.astimezone(BERLIN).isoformat(), "v": round(v, 3)} for k, v in sorted(s.items())]


def add_series(*items: dict[datetime, float]) -> dict[datetime, float]:
    keys = set().union(*(x.keys() for x in items)) if items else set()
    out: dict[datetime, float] = {}
    for k in keys:
        vals = [x.get(k) for x in items]
        if any(v is not None for v in vals):
            out[k] = sum(v or 0.0 for v in vals)
    return out


def add_series_complete(*items: dict[datetime, float]) -> dict[datetime, float]:
    """Sum only timestamps present in every input series.

    For the consolidated RES chart we do not want a missing Solar/Onshore/Offshore
    component to be silently treated as zero.
    """
    if not items or any(not item for item in items):
        return {}
    keys = set(items[0])
    for item in items[1:]:
        keys &= set(item)
    return {k: sum(item[k] for item in items) for k in keys}


def subtract_series(a: dict[datetime, float], b: dict[datetime, float]) -> dict[datetime, float]:
    keys = set(a) & set(b)
    return {k: a[k] - b[k] for k in keys}


def cross_border(afrr_in: dict | None, afrr_out: dict | None, mfrr_in: dict | None, mfrr_out: dict | None) -> dict[datetime, float]:
    """Balancing energy exchanged across borders, net, + = German need covered
    from abroad: aFRR through PICASSO and IGCC plus mFRR through MARI. MARI is
    zero in about 99 % of quarter-hours; where it is missing, the aFRR part stands."""
    a = subtract_series(afrr_in or {}, afrr_out or {})
    mm = subtract_series(mfrr_in or {}, mfrr_out or {})
    return {t: v + mm.get(t, 0.0) for t, v in a.items()}


def latest_point(s: dict[datetime, float], now: datetime | None = None) -> tuple[datetime, float] | None:
    if not s:
        return None
    now = now or datetime.now(BERLIN)
    candidates = [(k, v) for k, v in s.items() if k <= now]
    if not candidates:
        return None
    return max(candidates, key=lambda kv: kv[0])


def latest_before(s: dict[datetime, float], now: datetime | None = None) -> float | None:
    point = latest_point(s, now)
    return point[1] if point else None


def max_created(rows: list[dict[str, Any]]) -> str | None:
    """Latest document creation timestamp exposed by ENTSO-E, if present."""
    vals: list[datetime] = []
    for r in rows:
        raw = r.get("created")
        if not raw:
            continue
        try:
            vals.append(parse_dt(raw))
        except Exception:
            continue
    return max(vals).astimezone(BERLIN).isoformat() if vals else None


def latest_timestamp(s: dict[datetime, float], now: datetime | None = None) -> str | None:
    point = latest_point(s, now)
    return point[0].isoformat() if point else None


def point_at_or_before(
    s: dict[datetime, float], target: datetime, tolerance: timedelta = timedelta(minutes=20)
) -> tuple[datetime, float] | None:
    candidates = [(k, v) for k, v in s.items() if k <= target]
    if not candidates:
        return None
    point = max(candidates, key=lambda kv: kv[0])
    if target - point[0] > tolerance:
        return None
    return point


def change_windows(
    s: dict[datetime, float], as_of: datetime | None = None, windows: tuple[int, ...] = (15, 30, 60)
) -> dict[str, float | None]:
    """Change versus approximately 15/30/60 minutes earlier.

    We require a nearby historical MTU instead of silently comparing a 15-minute
    metric with a point several hours old when a source is sparse or delayed.
    """
    ref = latest_point(s, as_of)
    if not ref:
        return {f"d{m}_mw": None for m in windows}
    ref_t, ref_v = ref
    out: dict[str, float | None] = {}
    for minutes in windows:
        prev = point_at_or_before(s, ref_t - timedelta(minutes=minutes))
        out[f"d{minutes}_mw"] = round(ref_v - prev[1], 3) if prev else None
    return out


def mean_series(rows: list[dict[str, Any]], category: str | None = None) -> dict[datetime, float]:
    buckets: dict[datetime, list[float]] = {}
    for r in rows:
        if category is not None and r.get("category") != category:
            continue
        buckets.setdefault(r["ts"], []).append(float(r["value"]))
    return {t: float(statistics.mean(vals)) for t, vals in buckets.items()
            if vals and max(vals) - min(vals) < 0.00001}


def latest_revision_rows(rows: list[dict[str, Any]], identity_fields: tuple[str, ...]) -> list[dict[str, Any]]:
    """Keep only the latest ENTSO-E revision for each logical time-series point."""
    chosen: dict[tuple[Any, ...], tuple[tuple[int, datetime], dict[str, Any]]] = {}
    for r in rows:
        try:
            rev = int(r.get("revision") or 0)
        except (TypeError, ValueError):
            rev = 0
        try:
            created = parse_dt(r.get("created")) if r.get("created") else datetime.min.replace(tzinfo=UTC)
        except Exception:
            created = datetime.min.replace(tzinfo=UTC)
        key = tuple(r.get(field) for field in identity_fields)
        rank = (rev, created)
        if key not in chosen or rank >= chosen[key][0]:
            chosen[key] = (rank, r)
    return [item[1] for item in chosen.values()]


def latest_revision_groups(rows: list[dict[str, Any]], identity_fields: tuple[str, ...],
                           member_field: str = "direction") -> list[dict[str, Any]]:
    """Newest revision per logical point, keeping all members of that revision.

    A86 publishes one MTU as separate A01/A02 series. If a revision flips the
    direction (intermediate: surplus, final: deficit), keying the revision by
    direction would keep BOTH and net them. Here the newest revision per
    identity wins as a whole; duplicates inside it are collapsed per member.
    """
    best: dict[tuple[Any, ...], tuple[int, datetime]] = {}
    for r in rows:
        key = tuple(r.get(f) for f in identity_fields)
        rank = _row_rank(r)
        if key not in best or rank > best[key]:
            best[key] = rank
    chosen: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        key = tuple(r.get(f) for f in identity_fields)
        if _row_rank(r) == best[key]:
            chosen[(*key, r.get(member_field))] = r
    return list(chosen.values())


# ENTSO-E DDD v3r4, TR 17.1.H: the total imbalance volume D is published per ISP
# as an absolute MWh value plus an explicit indicator (surplus/deficit/balance);
# D > 0 = surplus (system long), D < 0 = deficit (system short). The TP encodes
# the indicator as flowDirection: A01 = surplus, A02 = deficit, A03 = balanced
# (same mapping as entsoe-py; verified against the NRV-Saldo sign). businessType
# A19 = "Balance energy deviation". Other business types (e.g. the separately
# published MV-SV value) must never be summed into D.
IMBALANCE_SIGN = {"A01": 1.0, "A02": -1.0, "A03": 0.0}

# v5.4 switch: set NTP_IMBALANCE_NOWCAST=0 to return exactly to v5.3 behaviour.
NTP_IMBALANCE_NOWCAST = os.getenv("NTP_IMBALANCE_NOWCAST", "1").strip().lower() not in ("0", "false", "no", "off")
RZ_COLUMN_BY_AREA = {"50HERTZ": "50Hertz", "AMPRION": "Amprion", "TENNET_DE": "TenneT TSO", "TRANSNETBW": "TransnetBW"}


def imbalance_nowcast(a86_by_area: dict[str, dict[datetime, float]], rz_by_column: dict[str, dict[datetime, float]],
                      a86_total: dict[datetime, float],
                      nrv: dict[datetime, float] | None = None) -> dict[datetime, float]:
    """Germany-wide imbalance (MWh) for the MTUs the A86 sum does not cover yet.

    The TSOs publish the same per-area figure twice: ENTSO-E A86 = -RZ-Saldo/4
    from netztransparenz (live check 24.09.2026: exact for 50Hertz, TenneT and
    TransnetBW, r = -0.989 for Amprion), but netztransparenz is up to ~17 min
    earlier (TenneT). Per area the published A86 value wins; only a missing one
    is filled from -RZ/4. Only MTUs after the last complete A86 sum and covered
    by all four areas are returned. The UI marks them as preliminary.

    Fallback (v5.6): an MTU that is still not covered by all four areas takes
    the Germany-wide NRV-Saldo instead (-NRV/4). NRV-Saldo is the sum of the
    four RZ-Saldi (live check 28.09.2026: max. deviation 3 MW over 63 MTUs).
    """
    last = max(a86_total) if a86_total else None
    times = set().union(*(set(v) for v in rz_by_column.values())) if rz_by_column else set()
    out: dict[datetime, float] = {}
    for t in sorted(times):
        if last is not None and t <= last:
            continue
        total = 0.0
        for area, column in RZ_COLUMN_BY_AREA.items():
            if t in a86_by_area.get(area, {}):
                total += a86_by_area[area][t]
            elif t in rz_by_column.get(column, {}):
                total += -rz_by_column[column][t] / 4
            else:
                break
        else:
            out[t] = total
    for t, v in (nrv or {}).items():
        if (last is None or t > last) and t not in out:
            out[t] = -v / 4
    return dict(sorted(out.items()))
IMBALANCE_BUSINESS = (None, "A19")


def imbalance_volume_series(rows: list[dict[str, Any]]) -> tuple[dict[datetime, float], dict[str, list[str]]]:
    """Signed A86 volume in MWh per MTU for ONE area. Unknown codes are dropped
    and reported instead of being guessed as positive."""
    out: dict[datetime, float] = {}
    ignored: dict[str, set[str]] = {"business": set(), "direction": set(), "unit": set()}
    for r in rows:
        business = r.get("business")
        if business not in IMBALANCE_BUSINESS:
            ignored["business"].add(str(business))
            continue
        sign = IMBALANCE_SIGN.get(r.get("direction"))
        if sign is None:
            ignored["direction"].add(str(r.get("direction")))
            continue
        value = float(r["value"])
        unit = (r.get("unit") or "MWH").upper()
        if unit == "MAW":  # average MW over the ISP -> MWh
            value *= parse_iso_duration(r.get("resolution") or "PT15M").total_seconds() / 3600
        elif unit != "MWH":
            ignored["unit"].add(unit)
            continue
        out[r["ts"]] = out.get(r["ts"], 0.0) + sign * value
    return out, {k: sorted(v) for k, v in ignored.items() if v}


DOC_STATUS = {"A01": "intermediate", "A02": "final", "X01": "estimated"}


def publication_status(rows: list[dict[str, Any]], t: datetime | None) -> str | None:
    """'final' only if every contributing document at MTU t says so; any explicit
    intermediate/estimated flag -> 'preliminary'; no flag at all -> None."""
    if t is None:
        return None
    states = {DOC_STATUS.get(r.get("doc_status")) for r in rows if r.get("ts") == t}
    if not states:
        return None
    if states == {"final"}:
        return "final"
    if states & {"intermediate", "estimated"}:
        return "preliminary"
    return None


def trailing_mean(s: dict[datetime, float], as_of: datetime | None, n: int = 4,
                  step: timedelta = timedelta(minutes=15)) -> float | None:
    """Mean over the last n contiguous MTUs ending at as_of; None if any is missing.

    The newest MTU is the least reliable one (TR 16.1.B/C: estimated first,
    updated with measured values later). A 1-hour mean is shown next to it."""
    if as_of is None:
        return None
    vals = [s.get(as_of - i * step) for i in range(n)]
    if any(v is None for v in vals):
        return None
    return statistics.mean(vals)


PAST_DAY_CACHE_SECONDS = int(os.getenv("ENTSOE_PAST_DAY_CACHE_SECONDS", "3600"))


def ttl_for(d: Date, base: int) -> int:
    """Past delivery days change rarely (late revisions only); cache them longer
    so date browsing does not burn ~115 upstream calls per 4 minutes. Except
    yesterday during the night: its last quarter hours are still coming in."""
    now = datetime.now(BERLIN)
    settled = d < now.date() and not (d == (now - SHOW_EVENING_UNTIL).date())
    return max(base, PAST_DAY_CACHE_SECONDS) if settled else base


def cache_key(panel: str, d: Date, neighbors: list[str] | None = None) -> str:
    """Single source of truth for panel cache keys (fetch functions + refresher)."""
    key = f"{panel}:v5:{d.isoformat()}"
    return f"{key}:{','.join(neighbors)}" if neighbors is not None else key


def panel_content(panel: str, value: dict[str, Any], at: datetime) -> tuple[Any, ...]:
    """What the page shows, without the clock times that change on every run."""
    body = {k: v for k, v in value.items() if k != "updated"}
    if panel == "outages" and isinstance(body.get("kpi"), dict):
        body["kpi"] = {k: v for k, v in body["kpi"].items() if k not in ("as_of", "compare_to")}
    return body, staleness(panel, value, at).get("stale")


def keep_stamp_if_unchanged(key: str, value: Any) -> Any:
    """The page downloads a panel when its `updated` changes. A rebuild with the
    same content keeps the old stamp (measured 21.12.2026: about half of the
    rebuilds or more); when it was last checked is in REFRESHER.last_ok."""
    before = CACHE.get_stale(key, STALE_MAX_SECONDS)
    if not isinstance(before, dict) or not isinstance(value, dict):
        return value
    try:
        built = parse_dt(before["updated"]).astimezone(BERLIN)
    except (KeyError, TypeError, ValueError, AttributeError):
        return value
    panel = key.split(":", 1)[0]
    same = panel_content(panel, before, built) == panel_content(panel, value, datetime.now(BERLIN))
    return {**value, "updated": before["updated"]} if same else value


def cached(key: str, ttl: int, force: bool, fn):
    if not force:
        hit = CACHE.get(key)
        if hit is not None:
            return hit
        # Stale-while-revalidate: for panels the background refresher keeps
        # warm, an expired value is returned at once instead of making this
        # visitor wait ~30 s for ~115 upstream calls. The refresher replaces it.
        if REFRESHER.manages(key):
            stale = CACHE.get_stale(key, STALE_MAX_SECONDS)
            if stale is not None:
                return stale
    with CACHE_LOCKS_GUARD:
        entry = CACHE_LOCKS.get(key)
        if entry is None:
            entry = [threading.Lock(), 0]
            CACHE_LOCKS[key] = entry
        entry[1] += 1
        lock = entry[0]
    lock.acquire()
    try:
        if not force:
            hit = CACHE.get(key)
            if hit is not None:
                return hit
        return CACHE.set(key, keep_stamp_if_unchanged(key, fn()), ttl)
    finally:
        lock.release()
        with CACHE_LOCKS_GUARD:
            current = CACHE_LOCKS.get(key)
            if current is entry:
                current[1] -= 1
                if current[1] <= 0:
                    CACHE_LOCKS.pop(key, None)


# v5.9: one late control area must not freeze the German totals (app/gapfill.py).
# GAPFILL=0 returns exactly to v5.8 behaviour.
GAPFILL = os.getenv("GAPFILL", "1").strip().lower() not in ("0", "false", "no", "off")
GAPFILL_AFTER_MINUTES = int(os.getenv("GAPFILL_AFTER_MINUTES", "75"))
# Official actuals older than this on the live day turn the status bar yellow.
STALE_ACTUAL_MINUTES = int(os.getenv("STALE_ACTUAL_MINUTES", "90"))
QH = timedelta(minutes=15)


def behind(official: dict[datetime, float], start: datetime, d: Date, now: datetime | None = None) -> bool:
    """Live day only: the newest official MTU ended more than GAPFILL_AFTER_MINUTES ago."""
    now = now or datetime.now(BERLIN)
    if not GAPFILL or d != now.date():
        return False
    newest_end = max(official) + QH if official else start
    return now - newest_end > timedelta(minutes=GAPFILL_AFTER_MINUTES)


def _area_documents(params_for, start: datetime, end: datetime) -> dict[str, list[dict[str, Any]]]:
    """The same document for each German control area, in parallel.

    A failed request raises: an area whose request failed must never look
    like an area that has not delivered."""
    def one(area: str) -> list[dict[str, Any]]:
        try:
            return parse_timeseries(entsoe_request(params_for(AREAS[area]), start, end))
        except LookupError:
            return []
    with ThreadPoolExecutor(max_workers=len(BALANCING_AREAS)) as pool:
        return dict(zip(BALANCING_AREAS, pool.map(one, BALANCING_AREAS)))


def _rows_or_empty(params: dict[str, Any], start: datetime, end: datetime) -> list[dict[str, Any]]:
    try:
        return parse_timeseries(entsoe_request(params, start, end))
    except LookupError:
        return []


def bridge_totals(late: dict[str, tuple[dict[datetime, float], dict[datetime, float]]], start: datetime, end: datetime, d: Date, *,
                  kind: str, pick, area_params, total_params, forecast_params, cross: bool, floor: float | None,
                  proxy_for=None) -> dict[str, dict[str, Any]]:
    """gapfill.fill() for every series in `late` (name -> official today, German day-ahead today).

    Costs 4 requests (the control areas, yesterday and today) plus one per
    lagging area (its day-ahead forecast); yesterday's German total is cached
    for an hour. pick(rows, name) extracts one series from parsed rows."""
    lo = start - timedelta(days=1)
    rows = _area_documents(area_params, lo, end)
    previous = cached(f"gapfill:{kind}:prev:{d.isoformat()}", 3600, False, lambda: _rows_or_empty(total_params, lo, start))
    forecasts: dict[str, list[dict[str, Any]]] = {}
    out: dict[str, dict[str, Any]] = {}
    for name, (official, day_ahead) in late.items():
        by_area = {a: pick(rows[a], name, False) for a in BALANCING_AREAS}
        lagging = gapfill.lagging_areas({a: gapfill.last_time(s) for a, s in by_area.items() if s})
        for area in lagging:
            if area not in forecasts:
                forecasts[area] = _rows_or_empty(forecast_params(AREAS[area]), lo, end)
        proxy = None
        if proxy_for and lagging:
            try:
                proxy = proxy_for(name, lo, end)
            except Exception as e:  # optional source: fall back to the anchored estimate
                log_upstream(f"gapfill proxy {name}", e)
        res = gapfill.fill({**pick(previous, name, False), **official}, by_area,
                           {area: pick(forecasts[area], name, True) for area in lagging}, day_ahead, start, end,
                           cross=cross, proxy_by_area=proxy, floor=floor)
        res["lagging"] = lagging
        out[name] = res
    return out


BRIDGE_KEEP_SECONDS = 1800


def bridge_or_last(kind: str, d: Date, fn) -> tuple[dict[str, dict[str, Any]], str | None]:
    """Run the bridge; if it fails, reuse the last good one for up to 30 min.

    The bridge needs 5-6 answers from ENTSO-E. On a day when a control area
    is late the API is often slow as well (10.11.2026: gateway time-outs), and
    without this the tiles would flip between "74 min old, estimated" and
    "5 h old, official" from one refresh to the next. A reused bridge is not
    extended; official values always win over it (see callers)."""
    key = f"gapfill:{kind}:last:{d.isoformat()}"
    try:
        return CACHE.set(key, fn(), BRIDGE_KEEP_SECONDS), None
    except Exception as e:  # the official view must never depend on the bridge
        log_upstream(f"gapfill {kind}", e)
        last = CACHE.get(key)
        return (last, "kept") if last is not None else ({}, "error")


def gap_info(results: dict[str, dict[str, Any]], filled: dict[datetime, float], merge: dict[str, Any] | None = None) -> dict[str, Any]:
    """What the UI needs: who lags since when, what is estimated and how."""
    lagging: dict[str, str | None] = dict((merge or {}).get("lagging") or {})
    for res in results.values():
        for area, t in res.get("lagging", {}).items():
            iso = t.isoformat() if t else None
            if area not in lagging or iso is None or (lagging[area] is not None and iso < lagging[area]):
                lagging[area] = iso
    areas = set((merge or {}).get("estimated_areas") or [])
    methods: dict[str, str] = dict((merge or {}).get("methods") or {})
    for name, res in results.items():
        areas |= set(res["missing"].values())
        if res["methods"]:
            methods[name] = "+".join(sorted(set(res["methods"].values())))
    return {
        "state": "filled" if filled else "lagging",
        "lagging": lagging,
        "estimated_areas": sorted(areas),
        "methods": methods,
        "since": min(filled).isoformat() if filled else None,
        "through": max(filled).isoformat() if filled else None,
    }


def _gen_pick(rows: list[dict[str, Any]], name: str, forecast: bool) -> dict[datetime, float]:
    code = next(c for c, n in PSR.items() if n == name)
    return series(rows, code) if forecast else series(rows, code, consumption=False)


def _solar_proxy(name: str, lo: datetime, end: datetime) -> dict[str, dict[datetime, float]] | None:
    if name != "Solar" or not ntp.configured():
        return None
    return ntp.fetch_hochrechnung("Solar", lo, min(end, datetime.now(UTC) + QH))


FORECASTS = ForecastHistory()


def fetch_renewables(day: str | None, force: bool = False) -> dict[str, Any]:
    midnight, end, d = day_bounds(day)
    start = window_start(d)
    key = cache_key("renewables", d)

    def maybe_forecast(process_type: str, start: datetime = start, end: datetime = end) -> list[dict[str, Any]]:
        try:
            params = {"documentType": "A69", "processType": process_type, "in_Domain": AREAS["DE"]}
            # A01 does not change on the day. A40 comes in three steps (1-20 Dec
            # 2026: offshore 07:33, solar and onshore 08:03, last version 09:48),
            # A18 moves all day.
            fixed = process_type == "A01" or (process_type == "A40" and datetime.now(UTC) >= midnight + timedelta(hours=11))
            content = entsoe_fixed(params, start, end) if fixed else entsoe_live(params, start, end, keep=FORECAST_KEEP_SECONDS)
            return parse_timeseries(content)
        except LookupError:
            return []
        except RuntimeError as e:
            log_upstream(f"A69/{process_type}", e)
            return []

    def actuals() -> list[dict[str, Any]]:
        # Actuals do not exist yet for tomorrow; forecasts alone are still useful.
        try:
            return parse_timeseries(entsoe_live(
                {"documentType": "A75", "processType": "A16", "in_Domain": AREAS["DE"]}, start, end))
        except LookupError:
            return []

    def work():
        # ENTSO-E 14.1.D process types. A01 is the TSOs' day-ahead forecast,
        # published by D-1 18:00 (documented pre-auction runs: TenneT wind
        # 08:00, 50Hertz wind and solar 09:00), A40 the fixed D 08:00 intraday snapshot and
        # A18 the current/latest forecast. We also expose document creation
        # times as metadata because transport/revision timestamps can differ
        # slightly from the regulatory snapshot clock.
        # In parallel: one ENTSO-E answer takes up to 30 s on slow days, so
        # four in a row held the panel back by up to two minutes.
        now = datetime.now(BERLIN)
        live = is_live(d, now)
        # In the evening the next four hours reach into tomorrow (an hour earlier
        # for the comparison with an hour ago).
        ahead = live and now + timedelta(hours=5) > end
        with ThreadPoolExecutor(max_workers=6) as pool:
            jobs = [pool.submit(actuals)] + [pool.submit(maybe_forecast, p) for p in ("A01", "A40", "A18")]
            if ahead:   # the same documents tomorrow's panel uses from 23:45 on
                jobs += [pool.submit(maybe_forecast, p, end - EVENING, end + timedelta(days=1)) for p in ("A01", "A18")]
            actual_rows, da_rows, intraday_rows, current_rows, *tomorrow = [j.result() for j in jobs]

        payload: dict[str, Any] = {
            "date": d.isoformat(),
            "series": {},
            "updated": datetime.now(BERLIN).isoformat(),
            "scope": {"area": "DE", "type": "Member State", "eic": AREAS["DE"]},
            "forecast_definitions": {
                "day_ahead": "A01 · TSO day-ahead forecast, published by D-1 18:00 (documented runs: TenneT wind 08:00, 50Hertz wind and solar 09:00)",
                "intraday": "A40 · fixed D 08:00 intraday snapshot",
                "current": "A18 · current / latest forecast",
            },
        }

        actual_parts: list[dict[datetime, float]] = []
        da_parts: list[dict[datetime, float]] = []
        intraday_parts: list[dict[datetime, float]] = []
        current_parts: list[dict[datetime, float]] = []

        for code, name in PSR.items():
            actual = series(actual_rows, code, consumption=False)
            day_ahead = series(da_rows, code)
            intraday = series(intraday_rows, code)
            current = series(current_rows, code)

            payload["series"][f"{name} Actual"] = as_points(actual)
            payload["series"][f"{name} Current"] = as_points(current)
            payload["series"][f"{name} Intraday"] = as_points(intraday)
            payload["series"][f"{name} Day-ahead"] = as_points(day_ahead)

            payload["series"][f"{name} Forecast"] = as_points({**day_ahead, **intraday, **current})   # newest per quarter hour

            actual_parts.append(actual)
            da_parts.append(day_ahead)
            intraday_parts.append(intraday)
            current_parts.append(current)

        res_actual = add_series_complete(*actual_parts)
        res_da = add_series_complete(*da_parts)

        # v5.9: MTUs the German total lacks because one control area is late.
        # "<name> Actual" stays official-only; the bridged MTUs are separate
        # "... Fill" series, and the KPIs use official + fill.
        names = list(PSR.values())
        fills: dict[str, dict[str, Any]] = {}
        gap: dict[str, Any] = {"state": "not_needed" if GAPFILL else "off"}
        late = {name: (actual, day_ahead) for name, actual, day_ahead in zip(names, actual_parts, da_parts) if behind(actual, start, d)}
        if late:
            fills, problem = bridge_or_last("gen", d, lambda: bridge_totals(
                late, start, end, d, kind="gen", pick=_gen_pick, cross=True, floor=0.0, proxy_for=_solar_proxy,
                area_params=lambda eic: {"documentType": "A75", "processType": "A16", "in_Domain": eic},
                total_params={"documentType": "A75", "processType": "A16", "in_Domain": AREAS["DE"]},
                forecast_params=lambda eic: {"documentType": "A69", "processType": "A01", "in_Domain": eic}))
            if problem == "error":
                gap = {"state": "error"}
        # Official values always win, also over a bridge kept from an earlier refresh.
        tech_fill = {name: {t: v for t, v in fills.get(name, {}).get("values", {}).items() if t not in actual}
                     for name, actual in zip(names, actual_parts)}
        full_parts = [{**tech_fill[name], **actual} for name, actual in zip(names, actual_parts)]
        res_full = add_series_complete(*full_parts)
        res_fill = {t: v for t, v in res_full.items() if t not in res_actual}
        if fills:
            gap = gap_info(fills, res_fill)
        for name in names:
            payload["series"][f"{name} Actual Fill"] = as_points(tech_fill[name])
        res_intraday = add_series_complete(*intraday_parts)
        res_current = add_series_complete(*current_parts)
        res_live = {**res_da, **res_intraday, **res_current}
        # v5: the headline error has ONE fixed basis all day: day-ahead A01.
        # That is the forecast the DA auction priced. A18 "current" is updated
        # close to delivery and behaves like a nowcast for past MTUs, so an
        # error against it understates the surprise and changes meaning when
        # the basis switches during the day. The A40 intraday error is shown
        # separately, never mixed into the headline.
        miss_da = subtract_series(res_actual, res_da)
        miss_id = subtract_series(res_actual, res_intraday)
        miss_da_fill = subtract_series(res_fill, res_da)
        miss_id_fill = subtract_series(res_fill, res_intraday)
        miss_da_all = {**miss_da, **miss_da_fill}
        miss_id_all = {**miss_id, **miss_id_fill}
        forecast_revision = subtract_series(res_current, res_da)

        payload["series"].update(
            {
                "RES Actual": as_points(res_actual),
                "RES Current": as_points(res_current),
                "RES Intraday": as_points(res_intraday),
                "RES Day-ahead": as_points(res_da),
                "RES Forecast": as_points(res_live),
                "RES Forecast Error": as_points(miss_da),
                "RES Forecast Error ID": as_points(miss_id),
                "RES Forecast Revision": as_points(forecast_revision),
                "RES Actual Fill": as_points(res_fill),
                "RES Forecast Error Fill": as_points(miss_da_fill),
            }
        )
        official_point = latest_point(miss_da)
        miss_point = latest_point(miss_da_all)
        id_point = point_at_or_before(miss_id_all, miss_point[0], timedelta(0)) if miss_point else None
        tech_error: dict[str, float | None] = {}
        for (code, name), actual, day_ahead in zip(PSR.items(), full_parts, da_parts):
            if miss_point and miss_point[0] in actual and miss_point[0] in day_ahead:
                tech_error[name] = round(actual[miss_point[0]] - day_ahead[miss_point[0]], 1)
            else:
                tech_error[name] = None
        day_so_far = [v for t, v in since(miss_da_all, midnight).items() if miss_point and t <= miss_point[0]]

        # Forecast revision for the quarter hours that have not started: the newest
        # forecast of each technology (A18, else A40, else day-ahead) against
        # day-ahead, and how much of that came in the last hour.
        kept = PARTS.kept("renewables", start)
        forward: dict[datetime, float] = {}
        rest_of_day: dict[datetime, float] = {}
        change, change_since = None, None
        if live:
            da_all, newer = [dict(p) for p in da_parts], [{**i, **c} for i, c in zip(intraday_parts, current_parts)]
            if tomorrow:
                for n, code in enumerate(PSR):
                    da_all[n].update(since(series(tomorrow[0], code), end))
                    newer[n].update(since(series(tomorrow[1], code), end))
            latest = add_series_complete(*({**a, **b} for a, b in zip(da_all, newer)))
            if not any(k["since"] is None and k["part"].startswith("A69") for k in kept):   # a missing forecast is no revision
                FORECASTS.add(now, latest)
            ahead_of_now = since(subtract_series(latest, add_series_complete(*da_all)), now)
            if any(t >= now for part in newer for t in part):
                forward = {t: v for t, v in ahead_of_now.items() if t < now + timedelta(hours=4)}
                rest_of_day = {t: v for t, v in ahead_of_now.items() if t < end}
            change_since = _floor15(now) - timedelta(hours=1)
            moved = subtract_series({t: latest[t] for t in forward}, FORECASTS.at(change_since) or {})
            change = statistics.mean(moved.values()) if moved else None
        revision_avg = statistics.mean(forward.values()) if forward else None

        err_1h = trailing_mean(miss_da_all, miss_point[0]) if miss_point else None
        payload["kpi"] = {
            "res_error_mw": round(miss_point[1], 1) if miss_point else None,
            "res_error_1h_mw": round(err_1h, 1) if err_1h is not None else None,
            "res_error_id_mw": round(id_point[1], 1) if id_point else None,
            "as_of": miss_point[0].isoformat() if miss_point else None,
            "forecast_basis": "day-ahead",
            "tech_error_mw": tech_error,
            "day_avg_error_mw": round(statistics.mean(day_so_far), 1) if day_so_far else None,
            "day_mae_mw": round(statistics.mean(abs(v) for v in day_so_far), 1) if day_so_far else None,
            "changes": change_windows(miss_da_all),
            # v5.9: the headline MTU is bridged (control-area sum, possibly with one estimated area).
            "estimated": bool(miss_point and miss_point[0] in res_fill),
            "official_as_of": official_point[0].isoformat() if official_point else None,
            "next4h_revision_avg_mw": round(revision_avg, 1) if revision_avg is not None else None,
            "next4h_change_mw": round(change, 1) if change is not None else None,
            "next4h_change_since": change_since.isoformat() if change_since else None,
            "next4h_points": len(forward),
            "next4h_window_start": min(forward).isoformat() if forward else None,
            "next4h_window_end": (max(forward) + timedelta(minutes=15)).isoformat() if forward else None,
            "rest_of_day_revision_avg_mw": round(statistics.mean(rest_of_day.values()), 1) if rest_of_day else None,
        }
        payload["freshness"] = {"actual_through": latest_timestamp(res_actual), "filled_through": latest_timestamp(res_fill)}
        payload["gapfill"] = gap
        payload["kept"] = kept
        return show_window(payload, d)

    return cached(key, ttl_for(d, CACHE_SECONDS), force, work)


def fetch_load(day: str | None, force: bool = False) -> dict[str, Any]:
    midnight, end, d = day_bounds(day)
    start = window_start(d)
    key = cache_key("load", d)

    def load_actual() -> dict[datetime, float]:
        try:
            return series(parse_timeseries(entsoe_live(
                {"documentType": "A65", "processType": "A16", "outBiddingZone_Domain": AREAS["DE"]}, start, end)))
        except LookupError:
            return {}

    def work():
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_actual = pool.submit(load_actual)
            fut_forecast = pool.submit(lambda: series(parse_timeseries(entsoe_fixed(
                {"documentType": "A65", "processType": "A01", "outBiddingZone_Domain": AREAS["DE"]}, start, end))))
            actual, forecast = fut_actual.result(), fut_forecast.result()
        # Renewables come from the cache (refreshed before load by the
        # background refresher); forcing load must not refetch them again.
        ren = fetch_renewables(d.isoformat(), force=False)
        rs = ren["series"]
        res_actual = {parse_dt(p["t"]): p["v"] for p in rs.get("RES Actual", [])}
        res_da = {parse_dt(p["t"]): p["v"] for p in rs.get("RES Day-ahead", [])}
        residual_actual = subtract_series(actual, res_actual)
        residual_da = subtract_series(forecast, res_da)
        surprise = subtract_series(residual_actual, residual_da)

        # v5.9: bridge a late control area (see fetch_renewables). Official
        # series stay official-only; "... Fill" holds the bridged MTUs.
        load_fill: dict[datetime, float] = {}
        gap: dict[str, Any] = {"state": "not_needed" if GAPFILL else "off"}
        results: dict[str, dict[str, Any]] = {}
        if behind(actual, start, d):
            results, problem = bridge_or_last("load", d, lambda: bridge_totals(
                {"Load": (actual, forecast)}, start, end, d, kind="load", cross=False, floor=None,
                pick=lambda rows, name, is_forecast: series(rows),
                area_params=lambda eic: {"documentType": "A65", "processType": "A16", "outBiddingZone_Domain": eic},
                total_params={"documentType": "A65", "processType": "A16", "outBiddingZone_Domain": AREAS["DE"]},
                forecast_params=lambda eic: {"documentType": "A65", "processType": "A01", "outBiddingZone_Domain": eic}))
            if problem == "error":
                gap = {"state": "error"}
            load_fill = {t: v for t, v in results.get("Load", {}).get("values", {}).items() if t not in actual}
        load_full = {**load_fill, **actual}
        res_full = {**res_actual, **{parse_dt(p["t"]): p["v"] for p in rs.get("RES Actual Fill", [])}}
        residual_full = subtract_series(load_full, res_full)
        residual_fill = {t: v for t, v in residual_full.items() if t not in residual_actual}
        surprise_fill = subtract_series(residual_fill, residual_da)
        surprise_all = {**surprise, **surprise_fill}
        ren_gap = ren.get("gapfill") or {}
        if results or residual_fill:
            gap = gap_info(results, residual_fill, merge=ren_gap if ren_gap.get("state") in ("filled", "lagging") else None)
        elif gap["state"] == "not_needed" and ren_gap.get("state") in ("lagging", "error"):
            gap = dict(ren_gap)  # the residual load is stale because the renewables are

        rp = latest_point(residual_full)
        sp = latest_point(surprise_all)
        surprise_1h = trailing_mean(surprise_all, sp[0]) if sp else None
        lp = latest_point(subtract_series(load_full, forecast))
        so_far = [v for t, v in since(surprise_all, midnight).items() if sp and t <= sp[0]]
        return show_window({
            "date": d.isoformat(),
            "updated": datetime.now(BERLIN).isoformat(),
            "scope": {"area": "DE", "type": "Member State", "eic": AREAS["DE"]},
            "series": {
                "Load Actual": as_points(actual),
                "Load Forecast": as_points(forecast),
                "Residual Load Actual": as_points(residual_actual),
                "Residual Load Forecast": as_points(residual_da),
                "Residual Load Surprise": as_points(surprise),
                "Load Actual Fill": as_points(load_fill),
                "Residual Load Actual Fill": as_points(residual_fill),
                "Residual Load Surprise Fill": as_points(surprise_fill),
            },
            "kpi": {
                "residual_load_mw": round(rp[1], 1) if rp else None,
                "as_of": rp[0].isoformat() if rp else None,
                "residual_surprise_mw": round(sp[1], 1) if sp else None,
                "residual_surprise_1h_mw": round(surprise_1h, 1) if surprise_1h is not None else None,
                "surprise_as_of": sp[0].isoformat() if sp else None,
                "forecast_basis": "day-ahead load − day-ahead RES",
                "load_error_mw": round(lp[1], 1) if lp else None,
                "day_avg_surprise_mw": round(statistics.mean(so_far), 1) if so_far else None,
                "changes": change_windows(residual_full),
                "estimated": bool(sp and sp[0] in residual_fill),
                "official_as_of": latest_timestamp(surprise),
            },
            # The residual load is only as fresh as its older input.
            "freshness": {"actual_through": latest_timestamp(actual), "residual_through": latest_timestamp(residual_actual),
                          "filled_through": latest_timestamp(residual_fill)},
            "gapfill": gap,
            "kept": PARTS.kept("load", start),
        }, d)

    return cached(key, ttl_for(d, CACHE_SECONDS), force, work)


def _one_flow(doc_type: str, source: str, dest: str, start: datetime, end: datetime, contract: str | None = None) -> tuple[dict[datetime, float], str]:
    params = {"documentType": doc_type, "in_Domain": AREAS[dest], "out_Domain": AREAS[source]}
    if contract:
        params["contract_MarketAgreement.Type"] = contract
    try:
        # Day-ahead schedules (A09 A01) are fixed the day before; physical flows
        # (A11) every run; total schedules (A09 A05) every other run: with the
        # border job every 2 min and 180 s, an answer up to 60 s late still
        # expires in time.
        if (doc_type, contract) == ("A09", "A01"):
            content = entsoe_fixed(params, start, end)
        else:
            content = entsoe_live(params, start, end, ttl=TOTAL_SCHEDULE_SECONDS if contract == "A05" else 0)
        values = flow_series(parse_timeseries(content))
        return values, "ok" if values else "empty"
    except LookupError:
        return {}, "no_data"
    except Exception as e:
        log_upstream(f"{doc_type}{'/' + contract if contract else ''} {source}->{dest}", e)
        return {}, "error"


def _directional_net(imports: dict[datetime, float], import_state: str, exports: dict[datetime, float], export_state: str) -> tuple[dict[datetime, float], str]:
    """Build import-minus-export without turning request errors/gaps into zero."""
    if "error" in (import_state, export_state):
        return {}, "error"
    if import_state in ("no_data", "empty") and export_state in ("no_data", "empty"):
        return {}, "no_data"
    if imports and exports:
        keys = set(imports) & set(exports)
        return {t: imports[t] - exports[t] for t in keys}, "ok" if keys else "partial"
    if imports and export_state in ("no_data", "empty"):
        return dict(imports), "single_direction"
    if exports and import_state in ("no_data", "empty"):
        return {t: -v for t, v in exports.items()}, "single_direction"
    return {}, "partial"


def _value_at(s: dict[datetime, float], t: datetime) -> float | None:
    return s.get(t)


def fetch_borders(day: str | None, neighbors: list[str], force: bool = False) -> dict[str, Any]:
    _, end, d = day_bounds(day)
    start = window_start(d)
    neighbors = list(dict.fromkeys(n for n in neighbors if n in ALL_NEIGHBORS))
    if not neighbors:
        neighbors = DEFAULT_NEIGHBORS
    key = cache_key("borders", d, neighbors)

    # A09 contract types: A01 = day-ahead, A05 = total (all horizons incl.
    # intraday). Total − DA = cross-border intraday trade.
    # Physical − total ("unscheduled") must be read differently per level
    # (ENTSO-E DDD v3r4, TR 12.1.F/12.1.G). Commercial schedules exclude by
    # definition: remedial actions (redispatch/countertrading), balancing-energy
    # exchange, emergency assistance and unintended flows.
    # * Per border: loop/transit flows dominate; on flow-based (Core) borders the
    #   scheduled exchange is itself a computed decomposition of net positions
    #   (Euphemia bilateral topology), so part of it is an allocation artefact.
    # * Sum over ALL borders: loop flows cancel. Live check 23./24.09.2026: the
    #   remainder swung by +-1.1-1.4 GW (sd) and correlated only weakly with the
    #   NRV-Saldo (r 0.13-0.21); countertrading DE->DK1 reached 2.2 GW. It is a
    #   mix of remedial actions, balancing exchange and publication
    #   inconsistencies - context, not a trading signal.
    metrics = (("physical", "A11", None), ("scheduled", "A09", "A01"), ("total", "A09", "A05"))

    def work():
        result: dict[str, Any] = {
            "date": d.isoformat(), "updated": datetime.now(BERLIN).isoformat(),
            "scope": {"hub": "DE_LU", "type": "Bidding Zone", "eic": AREAS["DE_LU"]},
            "borders": {}, "series": {}, "coverage": {}, "flags": [],
        }
        tasks = {}
        with ThreadPoolExecutor(max_workers=12) as pool:
            for n in neighbors:
                for metric, doc, contract in metrics:
                    tasks[pool.submit(_one_flow, doc, n, "DE_LU", start, end, contract)] = (n, metric, "import")
                    tasks[pool.submit(_one_flow, doc, "DE_LU", n, start, end, contract)] = (n, metric, "export")
            temp: dict[tuple[str, str, str], tuple[dict[datetime, float], str]] = {}
            for fut in as_completed(tasks):
                temp[tasks[fut]] = fut.result()

        nets: dict[str, dict[str, dict[datetime, float]]] = {m: {} for m, _, _ in metrics}
        for n in neighbors:
            status: dict[str, str] = {}
            border: dict[str, Any] = {}
            for metric, _, _ in metrics:
                imp, si = temp.get((n, metric, "import"), ({}, "error"))
                exp, se = temp.get((n, metric, "export"), ({}, "error"))
                net, state = _directional_net(imp, si, exp, se)
                status[metric] = state
                status[f"{metric}_import"] = si
                status[f"{metric}_export"] = se
                border[metric] = as_points(net)
                if net:
                    nets[metric][n] = net
            phys = nets["physical"].get(n, {})
            flag = None
            if len(phys) >= 8 and all(abs(v) < 0.5 for v in phys.values()):
                sched_vals = list(nets["total"].get(n, {}).values()) or list(nets["scheduled"].get(n, {}).values())
                flag = "zero_flow_all_day" if not sched_vals or all(abs(v) < 0.5 for v in sched_vals) else "zero_physical_with_schedule"
                result["flags"].append({"border": n, "flag": flag})
            border["status"] = status
            border["flag"] = flag
            result["borders"][n] = border

        def total_of(metric: str) -> dict[datetime, float]:
            # Only valid when every selected border has a series; no border is
            # silently treated as 0 MW.
            if len(nets[metric]) != len(neighbors):
                return {}
            return add_series_complete(*(nets[metric][n] for n in neighbors))

        totals_phys = total_of("physical")
        totals_da = total_of("scheduled")
        totals_total = total_of("total")
        id_trade = subtract_series(totals_total, totals_da)
        unscheduled = subtract_series(totals_phys, totals_total)
        result["series"]["Net Physical Import"] = as_points(totals_phys)
        result["series"]["Net DA Schedule"] = as_points(totals_da)
        result["series"]["Net Total Schedule"] = as_points(totals_total)
        result["series"]["Intraday Cross-border"] = as_points(id_trade)
        result["series"]["Unscheduled Flow"] = as_points(unscheduled)

        fp = latest_point(totals_phys)
        ref_t = fp[0] if fp else None

        def at_ref(series_: dict[datetime, float]) -> float | None:
            return series_.get(ref_t) if ref_t else None

        da_at = at_ref(totals_da)
        total_at = at_ref(totals_total)
        table = []
        for n in neighbors:
            row = {"border": n, "flag": result["borders"][n]["flag"]}
            for metric, _, _ in metrics:
                v = nets[metric].get(n, {}).get(ref_t) if ref_t else None
                row[metric] = round(v, 1) if v is not None else None
            row["unscheduled"] = round(row["physical"] - row["total"], 1) if row["physical"] is not None and row["total"] is not None else None
            row["intraday"] = round(row["total"] - row["scheduled"], 1) if row["total"] is not None and row["scheduled"] is not None else None
            table.append(row)
        result["table"] = table
        result["kpi"] = {
            "net_import_mw": round(fp[1], 1) if fp else None,
            "as_of": ref_t.isoformat() if ref_t else None,
            "da_schedule_mw": round(da_at, 1) if da_at is not None else None,
            "total_schedule_mw": round(total_at, 1) if total_at is not None else None,
            "intraday_xb_mw": round(total_at - da_at, 1) if total_at is not None and da_at is not None else None,
            "unscheduled_mw": round(fp[1] - total_at, 1) if fp and total_at is not None else None,
            "vs_da_schedule_mw": round(fp[1] - da_at, 1) if fp and da_at is not None else None,
            "selected_borders": neighbors,
            "complete_borders": len(nets["physical"]),
            "changes": change_windows(totals_phys, ref_t),
        }
        result["coverage"] = {
            "expected": len(neighbors), "physical_series": len(nets["physical"]),
            "scheduled_series": len(nets["scheduled"]), "total_series": len(nets["total"]),
            "physical_total_complete": bool(totals_phys),
            "scheduled_total_complete": bool(totals_da),
            "total_schedule_complete": bool(totals_total),
            "physical_borders": [n for n in neighbors if n in nets["physical"]],
            "scheduled_borders": [n for n in neighbors if n in nets["scheduled"]],
            "total_borders": [n for n in neighbors if n in nets["total"]],
        }
        # v5.9: the total needs every border; name the ones that hold it back.
        border_through = {n: max(nets["physical"][n]) for n in neighbors if nets["physical"].get(n)}
        newest = max(border_through.values(), default=None)
        result["freshness"] = {
            "physical_through": latest_timestamp(totals_phys),
            "lagging_borders": {n: t.isoformat() for n, t in sorted(border_through.items()) if newest - t > 2 * QH},
        }
        result["updated"] = datetime.now(BERLIN).isoformat()
        result["kept"] = PARTS.kept("borders", start)
        result["methodology"] = (
            "Positive = import into DE-LU. Intraday-XB = total schedule (A09/A05) - day-ahead schedule (A09/A01). "
            "Physical - total schedule: commercial schedules exclude remedial actions (redispatch/countertrading), "
            "balancing-energy exchange, emergency assistance and unintended flows (TR 12.1.F). Per border it is "
            "mostly loop/transit flow; on flow-based Core borders the bilateral schedule is a computed decomposition "
            "of net positions. Summed over all borders loop flows cancel; the remainder (live 23./24.09.2026: "
            "sd 1.1-1.4 GW, r 0.13-0.21 with the NRV-Saldo) mixes remedial actions, balancing exchange and "
            "publication inconsistencies and is not a trading signal.")
        return show_window(result, d)

    return cached(key, ttl_for(d, max(CACHE_SECONDS, 600)), force, work)

def _parse_outage_docs(content: bytes, zone: str, document_type: str) -> list[dict[str, Any]]:
    """Outage 3:0/4:x: dotted XML names are literal tags, not XPath paths."""
    out = []
    for doc in xml_documents(content):
        root = ET.fromstring(doc)
        meta = {"zone": zone, "document_type": document_type,
                "doc_mrid": text_of(root, "mRID"), "revision": text_of(root, "revisionNumber"),
                "created": text_of(root, "createdDateTime"), "docstatus": None}
        for node in root:
            if local_name(node.tag) == "docstatus":
                meta["docstatus"] = text_of(node, "value")
        # Preserve even a cancellation without points so it supersedes older revisions.
        if meta["docstatus"] in ("A09", "A13"):
            out.append({**meta, "tombstone": True})
            continue
        count_before = len(out)
        for ts in elements(root, "timeseries"):
            production_id = text_of(ts, "production_RegisteredResource.mRID", "registeredResource.mRID")
            generation_id = text_of(ts, "production_RegisteredResource.pSRType.powerSystemResources.mRID")
            production_name = text_of(ts, "production_RegisteredResource.name", "registeredResource.name")
            generation_name = text_of(ts, "production_RegisteredResource.pSRType.powerSystemResources.name")
            resource_id = (generation_id or production_id) if document_type == "A80" else production_id
            plant = (generation_name or production_name) if document_type == "A80" else production_name
            nominal_txt = text_of(ts, "production_RegisteredResource.pSRType.powerSystemResources.nominalP", "nominalP")
            nominal = float(nominal_txt) if nominal_txt is not None else None
            unit = text_of(ts, "quantity_Measure_Unit.name")
            if nominal is not None and (not math.isfinite(nominal) or nominal < 0):
                nominal = None
            if unit not in (None, "MAW"):
                nominal = None
            def event_time(prefix):
                date = text_of(ts, prefix + "_DateAndOrTime.date")
                clock = text_of(ts, prefix + "_DateAndOrTime.time")
                return parse_dt(date + "T" + clock) if date and clock else None
            event_start, event_end = event_time("start"), event_time("end")
            base = {**meta, "ts_mrid": text_of(ts, "mRID"), "resource_id": resource_id,
                    "production_id": production_id, "generation_id": generation_id,
                    "production_name": production_name, "plant": plant or resource_id or "Unknown unit",
                    "location": text_of(ts, "production_RegisteredResource.location.name"),
                    "psr": text_of(ts, "production_RegisteredResource.pSRType.psrType", "psrType"),
                    "business": text_of(ts, "businessType"), "nominal": nominal, "unit": unit,
                    "event_start": event_start, "event_end": event_end,
                    "reason_code": next((text_of(n, "code") for n in elements(root, "Reason") if text_of(n, "code")), None),
                    "reason_text": next((text_of(n, "text") for n in elements(root, "Reason") if text_of(n, "text")), None)}
            ts_before = len(out)
            curve = text_of(ts, "curveType") or "A03"
            for period in elements(ts, "Available_Period"):
                pstart = parse_dt(text_of(period, "start"))
                pend = parse_dt(text_of(period, "end"))
                step = parse_iso_duration(text_of(period, "resolution"))
                points = sorted((int(text_of(p, "position")), float(text_of(p, "quantity"))) for p in elements(period, "Point"))
                for i, (pos, available) in enumerate(points):
                    if pos < 1 or not math.isfinite(available) or available < 0:
                        raise ValueError("Invalid outage availability point")
                    seg_start = pstart + (pos - 1) * step
                    seg_end = min(pend, pstart + (points[i+1][0] - 1) * step) if i+1 < len(points) else pend
                    if curve == "A01":
                        seg_end = min(seg_end, seg_start + step)
                    if event_start: seg_start = max(seg_start, event_start)
                    if event_end: seg_end = min(seg_end, event_end)
                    if seg_start >= seg_end: continue
                    # Available above nominal (stale nominalP, e.g. after an upgrade) is a
                    # window without unavailability, not an unknown capacity.
                    unavailable = max(0.0, nominal - available) if nominal is not None else None
                    out.append({**base, "start": seg_start, "end": seg_end, "available": available,
                                "unavailable": unavailable, "quality": "ok" if unavailable is not None else "unknown_capacity"})
            if len(out) == ts_before:
                raise ValueError("Active outage TimeSeries has no usable Available_Period")
        if len(out) == count_before:
            raise ValueError("Active outage document has no usable TimeSeries")
    return out


def _outage_rank(r: dict[str, Any]) -> tuple[int, datetime]:
    return _row_rank(r)


def _latest_outage_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep latest document revision, then remove cancelled/withdrawn events."""
    docs: dict[tuple[Any, ...], tuple[tuple[int, datetime], str | None]] = {}
    for r in rows:
        doc_key = (r.get("zone"), r.get("document_type"), r.get("doc_mrid"))
        rank = _outage_rank(r)
        if doc_key not in docs or rank >= docs[doc_key][0]:
            docs[doc_key] = (rank, r.get("docstatus"))
    inactive_statuses = {"A09", "A13", "Cancelled", "Withdrawn", "cancelled", "withdrawn"}
    chosen: dict[tuple[Any, ...], tuple[tuple[int, datetime], dict[str, Any]]] = {}
    for r in rows:
        doc_key = (r.get("zone"), r.get("document_type"), r.get("doc_mrid"))
        latest_rank, latest_status = docs[doc_key]
        if _outage_rank(r) != latest_rank or latest_status in inactive_statuses or r.get("tombstone"):
            continue
        seg_key = (doc_key, r.get("resource_id"), r.get("ts_mrid"), r.get("start"), r.get("end"))
        if seg_key not in chosen or _outage_rank(r) >= chosen[seg_key][0]:
            chosen[seg_key] = (_outage_rank(r), r)
    return [x[1] for x in chosen.values()]


def _fetch_outage_pages(zone: str, document_type: str, start: datetime, end: datetime, max_pages: int = 25) -> tuple[list[dict[str, Any]], str, int]:
    """ENTSO-E outage endpoints are limited to 200 documents per request."""
    rows: list[dict[str, Any]] = []
    pages = 0
    for offset in range(0, max_pages * 200, 200):
        try:
            content = entsoe_request({"documentType": document_type, "biddingZone_domain": AREAS[zone], "offset": offset}, start, end)
        except LookupError:
            return rows, ("ok" if rows else "no_data"), pages
        except Exception as e:
            log_upstream(f"{document_type} {zone} offset={offset}", e)
            return rows, "error", pages
        pages += 1
        docs = xml_documents(content)
        try:
            parsed = _parse_outage_docs(content, zone, document_type)
        except (ValueError, TypeError, ET.ParseError) as e:
            log_upstream(f"{document_type} {zone} parse", e)
            return rows, "parse_error", pages
        rows.extend(parsed)
        # A page below the API's 200-document cap is terminal.
        if len(docs) < 200:
            return rows, ("ok" if rows else "empty"), pages
    LOG.warning("%s %s: outage result truncated after %d pages", document_type, zone, pages)
    return rows, "truncated", pages


OUTAGE_ZONES = ["DE_LU", "FR", "NL", "BE"]
OK_STATES = ("ok", "no_data", "empty")


def select_outage_rows(zone_rows: dict[str, list[dict[str, Any]]], states: dict[str, str]) -> tuple[list[dict[str, Any]], str | None, bool, int]:
    """Combine A80 unit notices with A77 plant notices without double counting.

    A80 (generation unit) is primary. An A77 (production unit) notice is added
    only when no A80 notice in the fetched window references the same
    production unit. Plants that report exclusively at plant level (typical
    for wind parks, many CCGTs) are therefore no longer dropped.
    Returns rows, source label, completeness flag and the number of A77-only
    production units that were added.
    """
    a80, a77 = zone_rows.get("A80", []), zone_rows.get("A77", [])
    a80_state, a77_state = states.get("A80"), states.get("A77")
    if a80_state in OK_STATES or a80:
        covered = {r.get("production_id") for r in a80 if r.get("production_id")}
        extra = [r for r in a77 if r.get("production_id") and r.get("production_id") not in covered] if a80 else list(a77)
        complete = a80_state == "ok" or (a80_state in ("no_data", "empty") and not a80)
        complete = complete and a77_state in OK_STATES
        added = len({r.get("production_id") or r.get("doc_mrid") for r in extra})
        if not a80 and not extra:
            return [], ("no events" if complete else None), complete, 0
        label = "A80" + (" + A77 plant-only" if extra else "") if a80 else "A77"
        return a80 + extra, label, complete, added
    if a77 and a77_state in OK_STATES:
        return list(a77), "A77 only (A80 failed)", False, 0
    return [], None, False, 0


def fetch_outages(day: str | None, force: bool = False) -> dict[str, Any]:
    start, end, d = day_bounds(day)
    zones = OUTAGE_ZONES
    key = cache_key("outages", d)
    # One extra day of history so that "change vs 24h earlier" can be derived.
    qstart = start - timedelta(days=1)
    parts_start = window_start(d)

    def work():
        raw_by_source: dict[tuple[str, str], list[dict[str, Any]]] = {}
        source_status: dict[str, dict[str, str]] = {z: {"A77": "pending", "A80": "pending"} for z in zones}
        page_counts: dict[str, dict[str, int]] = {z: {"A77": 0, "A80": 0} for z in zones}
        with ThreadPoolExecutor(max_workers=8) as pool:
            # A zone's notices are kept or replaced as a whole, never page by page.
            def notices(z: str, doc: str):
                return PARTS.get("outages", f"{doc}|{z}", parts_start, end, lambda: _fetch_outage_pages(z, doc, qstart, end),
                                 ok=lambda r: r[1] in OK_STATES)
            futs = {pool.submit(notices, z, doc): (z, doc) for z in zones for doc in ("A80", "A77")}
            for fut in as_completed(futs):
                z, doc = futs[fut]
                rows, status, pages = fut.result()
                raw_by_source[(z, doc)] = _latest_outage_rows(rows)
                source_status[z][doc] = status
                page_counts[z][doc] = pages

        all_rows: list[dict[str, Any]] = []
        selected_source: dict[str, str | None] = {}
        zone_complete: dict[str, bool] = {}
        a77_added: dict[str, int] = {}
        for z in zones:
            rows, label, ok, added = select_outage_rows(
                {"A80": raw_by_source.get((z, "A80"), []), "A77": raw_by_source.get((z, "A77"), [])}, source_status[z])
            all_rows.extend(rows)
            selected_source[z] = label
            a77_added[z] = added
            zone_complete[z] = ok and not any(r.get("unavailable") is None for r in rows if r["start"] < end and r["end"] > start)
        complete = all(zone_complete.values())
        all_rows = [r for r in all_rows if r["start"] < end and r["end"] > qstart]
        selected_rows = [r for r in all_rows if r["start"] < end and r["end"] > start]
        unknown_rows = [r for r in selected_rows if r.get("unavailable") is None]

        def event_key(r: dict[str, Any]) -> tuple[Any, ...]:
            resource = r.get("resource_id") or r.get("ts_mrid") or r.get("plant")
            document = r.get("doc_mrid") or r.get("ts_mrid") or resource
            return (r.get("zone"), r.get("document_type"), document, resource)

        def active_event_rows(rows: list[dict[str, Any]], t: datetime) -> list[dict[str, Any]]:
            chosen: dict[tuple[Any, ...], dict[str, Any]] = {}
            for r in rows:
                if not (r["start"] <= t < r["end"]):
                    continue
                if r.get("unavailable") is not None and float(r["unavailable"]) <= 0:
                    continue
                k = event_key(r)
                if k not in chosen or float(r.get("unavailable") or 0) > float(chosen[k].get("unavailable") or 0):
                    chosen[k] = r
            return list(chosen.values())

        def capacity_total(rows):
            # Overlapping notices for one resource contribute their maximum.
            units = {}
            for r in rows:
                k = (r["zone"], r.get("resource_id") or event_key(r))
                units[k] = max(units.get(k, 0.0), float(r.get("unavailable") or 0))
            return sum(units.values())

        shown = shown_from(d)
        grid = [shown + QH * i for i in range((end - shown) // QH)]
        by_zone: dict[str, dict[datetime, float]] = {z: {} for z in zones}
        for z in zones:
            zr = [r for r in all_rows if r["zone"] == z and r.get("unavailable") is not None]
            for t in grid:
                by_zone[z][t] = capacity_total(active_event_rows(zr, t))
        total_series = add_series_complete(*(by_zone[z] for z in zones)) if complete else {}

        now = datetime.now(BERLIN)
        ref = end - timedelta(minutes=15) if d < now.date() else start if d > now.date() else now
        ref24 = ref - timedelta(hours=24)
        active_rows = active_event_rows(selected_rows, ref)

        def zone_stats(z: str) -> dict[str, Any]:
            known = [r for r in all_rows if r["zone"] == z and r.get("unavailable") is not None]
            now_rows = active_event_rows(known, ref)
            before_rows = active_event_rows(known, ref24)
            forced_now = capacity_total([r for r in now_rows if r.get("business") == "A54"])
            forced_before = capacity_total([r for r in before_rows if r.get("business") == "A54"])
            total_now, total_before = capacity_total(now_rows), capacity_total(before_rows)
            ok = zone_complete[z]
            has_source = selected_source[z] is not None
            val = (lambda x: round(x, 1) if has_source else None)
            # Numbers stay visible when a zone is incomplete; the flag says so.
            return {
                "unavailable_mw": val(total_now),
                "forced_mw": val(forced_now),
                "planned_mw": val(capacity_total([r for r in now_rows if r.get("business") == "A53"])),
                "delta_24h_mw": val(total_now - total_before),
                "forced_delta_24h_mw": val(forced_now - forced_before),
                "active_events": len(now_rows), "complete": ok, "source": selected_source[z],
                "a77_plant_only_units": a77_added[z],
                "breakdown": outage_breakdown(now_rows, has_source),
            }
        zone_kpis = {z: zone_stats(z) for z in zones}

        upcoming_candidates = [r for r in selected_rows if ref < (r.get("event_start") or r["start"]) < end and (r.get("unavailable") is None or float(r["unavailable"]) > 0)]
        reportable_by_event: dict[tuple[Any, ...], dict[str, Any]] = {}
        upcoming_by_event: dict[tuple[Any, ...], dict[str, Any]] = {}
        for r in selected_rows:
            if r.get("unavailable") is not None and float(r["unavailable"]) <= 0:
                continue
            k = event_key(r)
            if k not in reportable_by_event or r["start"] < reportable_by_event[k]["start"]:
                reportable_by_event[k] = r
        for r in upcoming_candidates:
            k = event_key(r)
            if k not in upcoming_by_event or r["start"] < upcoming_by_event[k]["start"]:
                upcoming_by_event[k] = r
        reportable_rows = list(reportable_by_event.values())
        upcoming_rows = list(upcoming_by_event.values())
        display_rows = sorted(active_rows + upcoming_rows, key=lambda r: (0 if r in active_rows else 1, r["start"], -float(r.get("unavailable") or 0)))

        current_total = capacity_total(active_rows) if complete else None
        largest_active = max(active_rows, key=lambda r: float(r.get("unavailable") or 0), default=None)
        next_event = min(upcoming_rows, key=lambda r: r["start"], default=None)
        errors = [f"{z}:{doc}:{state}" for z, docs in source_status.items() for doc, state in docs.items() if state in ("error", "truncated", "parse_error")]
        no_data = [f"{z}:{doc}" for z, docs in source_status.items() for doc, state in docs.items() if state in ("no_data", "empty")]

        def published(r) -> datetime | None:
            try:
                return parse_dt(r["created"]) if r.get("created") else None
            except Exception:
                return None

        def notice(r):
            pub = published(r)
            try:
                rev = int(r.get("revision") or 1)
            except (TypeError, ValueError):
                rev = 1
            return {
                "zone": r["zone"], "plant": r["plant"], "psr": r["psr"], "fuel": PSR_NAMES.get(r.get("psr"), r.get("psr")),
                "source": r["document_type"],
                "unavailable_mw": round(r["unavailable"], 1) if r["unavailable"] is not None else None,
                "nominal_mw": r.get("nominal"), "available_mw": r.get("available"),
                "resource_id": r.get("resource_id"), "production_id": r.get("production_id"),
                "reason_code": r.get("reason_code"), "reason_text": r.get("reason_text"),
                "start": r["start"].isoformat(), "end": r["end"].isoformat(), "business": r["business"],
                "event_start": (r.get("event_start") or r["start"]).isoformat(),
                "event_end": (r.get("event_end") or r["end"]).isoformat(),
                "published": pub.isoformat() if pub else None, "revision": rev,
                "recent": bool(pub and ref24 <= pub <= max(ref, now)),
                "active": r in active_rows,
                "state": "active" if r in active_rows else "upcoming" if r["start"] > ref else "ended",
                **classify_notice(r),
            }
        representatives = {event_key(r): r for r in reportable_rows}
        representatives.update({event_key(r): r for r in upcoming_rows})
        representatives.update({event_key(r): r for r in active_rows})
        all_notices = sorted((notice(r) for r in representatives.values()),
            key=lambda r: ({"active": 0, "upcoming": 1, "ended": 2}[r["state"]], -(r["unavailable_mw"] or 0), r["start"], r["plant"]))
        recent = sorted((n for n in all_notices if n["recent"]), key=lambda n: n["published"] or "", reverse=True)

        return {
            "date": d.isoformat(), "updated": datetime.now(BERLIN).isoformat(), "from": shown.astimezone(BERLIN).isoformat(),
            "series": {z: as_points(by_zone[z]) if selected_source[z] is not None else [] for z in zones},
            "total_series": as_points(total_series),
            "top": [notice(r) for r in display_rows[:12]],
            "notices": all_notices,
            "recent": recent,
            "zones": zone_kpis,
            "breakdown": outage_breakdown(active_rows, complete),
            "kpi": {
                "de_unavailable_mw": zone_kpis["DE_LU"]["unavailable_mw"],
                "de_forced_mw": zone_kpis["DE_LU"]["forced_mw"],
                "de_delta_24h_mw": zone_kpis["DE_LU"]["delta_24h_mw"],
                "de_forced_delta_24h_mw": zone_kpis["DE_LU"]["forced_delta_24h_mw"],
                "unavailable_mw": round(current_total, 1) if current_total is not None else None,
                "as_of": ref.isoformat(), "compare_to": ref24.isoformat(),
                "scope": "A80 generation units + A77 plants without unit notices · DE-LU + FR + NL + BE",
                "coverage_complete": complete,
                "unknown_capacity_events": len({event_key(r) for r in unknown_rows}),
                "reportable_events": len(reportable_rows), "active_events": len(active_rows),
                "recent_notices": len(recent),
                "recent_forced_notices": sum(1 for n in recent if n["notice_type"] == "forced"),
                "largest_active_mw": round(largest_active["unavailable"], 1) if largest_active and largest_active["unavailable"] is not None else None,
                "largest_active_unit": largest_active["plant"] if largest_active else None,
                "next_event_at": next_event["start"].isoformat() if next_event else None,
                "next_event_mw": round(next_event["unavailable"], 1) if next_event and next_event["unavailable"] is not None else None,
                "next_event_unit": next_event["plant"] if next_event else None,
                "changes": change_windows(total_series, ref) if complete else {"d15_mw": None, "d30_mw": None, "d60_mw": None},
            },
            "source_status": source_status, "selected_source": selected_source,
            "page_counts": page_counts, "errors": errors, "no_data": no_data, "kept": PARTS.kept("outages", parts_start),
            "methodology": "A80 unit notices are primary. A77 plant notices are added only for production units without any A80 notice in the window, so plant-only reporters (wind parks, many CCGTs) are included without double counting. Overlapping notices for one resource contribute their maximum. Change vs 24h uses today's knowledge of both times; 'recent' uses the document's publication timestamp.",
        }

    return cached(key, ttl_for(d, max(CACHE_SECONDS, 900)), force, work)


def _query_control_area_document(document_type: str, area: str, start: datetime, end: datetime) -> tuple[list[dict[str, Any]], str]:
    params: dict[str, Any] = {"documentType": document_type, "controlArea_Domain": AREAS[area]}
    try:
        rows = parse_timeseries(entsoe_request(params, start, end))
        for r in rows:
            r["source_area"] = area
        return rows, "ok" if rows else "empty"
    except LookupError:
        return [], "no_data"
    except Exception as e:
        log_upstream(f"{document_type} {area}", e)
        return [], "error"


def _query_balancing_doc_with_fallback(document_type: str, start: datetime, end: datetime) -> tuple[list[dict[str, Any]], dict[str, str], str]:
    """Prefer a complete four-control-area set; otherwise try aggregate scopes.

    Returning a partial Germany aggregate as if it were complete can create a
    plausible but wrong A86 volume. We therefore try DE-LU/DE before exposing a
    partial control-area result, and callers can suppress partial numerics.
    """
    statuses: dict[str, str] = {}
    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(_query_control_area_document, document_type, area, start, end): area for area in BALANCING_AREAS}
        for fut in as_completed(futs):
            area = futs[fut]
            r, status = fut.result(); statuses[area] = status; rows.extend(r)
    control_complete = bool(rows) and all(statuses.get(area) == "ok" for area in BALANCING_AREAS)
    if control_complete:
        return rows, statuses, "German control areas"
    partial_rows = rows
    for area in ("DE_LU", "DE"):
        r, status = _query_control_area_document(document_type, area, start, end)
        statuses[area] = status
        if r:
            return r, statuses, area
    if partial_rows:
        return partial_rows, statuses, "German control areas (partial)"
    return [], statuses, "none"


def parse_aggregated_bids(content: bytes, process_type: str) -> list[dict[str, Any]]:
    """A24: offered, activated and unavailable quantities are independent MW fields."""
    out = []
    for doc in xml_documents(content):
        root = ET.fromstring(doc)
        process = text_of(root, "process.processType") or process_type
        if process != process_type:
            raise ValueError("Unexpected A24 process type")
        meta = {"created": text_of(root, "createdDateTime"), "revision": text_of(root, "revisionNumber"),
                "doc_mrid": text_of(root, "mRID"), "area_eic": text_of(root, "area_Domain.mRID"), "process": process}
        for ts in elements(root, "TimeSeries"):
            product = text_of(ts, "standard_MarketProduct.marketProductType", "original_MarketProduct.marketProductType", "marketProductType")
            base = {**meta, "mrid": text_of(ts, "mRID"), "product": product or "unspecified",
                    "direction": text_of(ts, "flowDirection.direction"), "unit": text_of(ts, "quantity_Measure_Unit.name"),
                    "cancelled": text_of(ts, "cancelledTS") == "A01"}
            if base["unit"] not in (None, "MAW"):
                raise ValueError("A24 activation must be in MAW")
            if base["direction"] not in ("A01", "A02"):
                raise ValueError("Unknown A24 direction")
            if base["cancelled"]:
                out.append({**base, "ts": None, "activated": None})
                continue
            for period in elements(ts, "Period"):
                pstart, pend = parse_dt(text_of(period, "start")), parse_dt(text_of(period, "end"))
                step = parse_iso_duration(text_of(period, "resolution"))
                points = []
                for point in elements(period, "Point"):
                    pos = int(text_of(point, "position"))
                    values = {}
                    for key, tag in (("offered", "quantity"), ("activated", "secondaryQuantity"), ("unavailable", "unavailable_Quantity.quantity")):
                        raw = text_of(point, tag)
                        values[key] = float(raw) if raw is not None else None
                        if values[key] is not None and (not math.isfinite(values[key]) or values[key] < 0):
                            raise ValueError("Invalid A24 quantity")
                    if pos < 1: raise ValueError("Invalid A24 position")
                    points.append((pos, values))
                points.sort(key=lambda x: x[0])
                for i, (pos, values) in enumerate(points):
                    stop = pstart + pos * step
                    if text_of(ts, "curveType") == "A03":
                        stop = pstart + (points[i+1][0]-1)*step if i+1 < len(points) else pend
                    t = pstart + (pos-1)*step
                    while t < min(stop, pend):
                        out.append({**base, **values, "ts": t, "resolution": text_of(period, "resolution")})
                        t += step
    return out


def _query_aggregated_bids(process_type: str, start: datetime, end: datetime, area: str) -> tuple[list[dict[str, Any]], str]:
    try:
        rows = parse_aggregated_bids(entsoe_request({"documentType": "A24", "area_Domain": AREAS[area], "processType": process_type}, start, end), process_type)
        for r in rows:
            if r.get("area_eic") and r["area_eic"] != AREAS[area]:
                raise ValueError("A24 response area mismatch")
            r["source_area"] = area
        rows = [r for r in rows if r["ts"] is None or start <= r["ts"] < end]
        return rows, "ok" if rows else "empty"
    except LookupError:
        return [], "no_data"
    except (ValueError, ET.ParseError) as e:
        log_upstream(f"A24/{process_type} {area} parse", e)
        return [], "parse_error"
    except Exception as e:
        log_upstream(f"A24/{process_type} {area}", e)
        return [], "error"


def _dedupe_bids(rows):
    # TimeSeries mRID is document-local and frequently just 1/2. It cannot
    # identify a country-wide series or separate products/areas.
    docs = {}
    for r in rows:
        key = (r.get("source_area"), r.get("process"), r.get("doc_mrid"))
        if r.get("doc_mrid"):
            docs[key] = max(docs.get(key, _row_rank(r)), _row_rank(r))
    chosen = {}
    for r in rows:
        dk = (r.get("source_area"), r.get("process"), r.get("doc_mrid"))
        if r.get("doc_mrid") and _row_rank(r) != docs[dk]: continue
        if r.get("cancelled") or r.get("ts") is None: continue
        key = (r.get("source_area"), r.get("process"), r.get("product"), r.get("direction"), r["ts"])
        # Revision numbers from unrelated documents are not comparable.
        rank = (_row_rank(r)[1], _row_rank(r)[0])
        if key not in chosen or rank >= chosen[key][0]: chosen[key] = (rank, r)
    return [r for _, r in chosen.values()]


def _activation_series(rows: list[dict[str, Any]]) -> tuple[dict[datetime, float], dict[datetime, float], dict[datetime, float]]:
    rows = _dedupe_bids(rows)
    # Each published area/process/product channel must cover a timestamp.
    # Missing activated quantities and absent opposite directions are unknown.
    parts = {"A01": {}, "A02": {}}
    for r in rows:
        if r.get("activated") is None: continue
        key = (r.get("source_area"), r.get("process"), r.get("product"))
        parts[r["direction"]].setdefault(key, {})[r["ts"]] = r["activated"]
    up = add_series_complete(*parts["A01"].values())
    down = add_series_complete(*parts["A02"].values())
    return up, down, subtract_series(up, down)


def _select_activation_rows(primary, fallback, processes):
    """Choose split processes OR generic fallback per area/product/direction/MTU.

    A51/A47 never supplement a split value, including a published zero.
    Offered-only generic points never stand in for activated MW.
    """
    primary, fallback = _dedupe_bids(primary), _dedupe_bids(fallback)
    channels = {}
    groups = {}
    for r in primary:
        if r.get("activated") is None: continue
        channel = (r.get("source_area"), r.get("product"), r.get("direction"))
        channels.setdefault(channel, set()).add(r["process"])
        groups.setdefault((*channel, r["ts"]), []).append(r)
    selected = {}
    for key, group in groups.items():
        if {r["process"] for r in group} == channels[key[:3]]:
            selected[key] = group
    for r in fallback:
        key = (r.get("source_area"), r.get("product"), r.get("direction"), r["ts"])
        # An unspecified-product aggregate may cover standard/specific products.
        # Never add it to an already selected product at the same area/direction/MTU.
        overlaps = any(k[0] == key[0] and k[2:] == key[2:] and
                       (key[1] in (None, "unspecified") or k[1] in (None, "unspecified")) for k in selected)
        if r.get("activated") is not None and key not in selected and not overlaps:
            selected[key] = [r]
    # Collapse split channels after choosing, retaining product and geography.
    return [{**group[0], "process": "selected", "activated": sum(r["activated"] for r in group),
             "selected_processes": sorted({r["process"] for r in group})} for group in selected.values()]


def _fetch_activation_family(family, start, end):
    primary_codes, fallback_code = (("A67", "A68"), "A51") if family == "aFRR" else (("A60", "A61"), "A47")
    status = {area: {} for area in BALANCING_AREAS}
    raw = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(_query_aggregated_bids, code, start, end, area): (area, code)
                   for area in BALANCING_AREAS for code in primary_codes}
        for fut in as_completed(futures):
            area, code = futures[fut]
            raw[area, code], status[area][code] = fut.result()
    per_area = {}; all_selected = []
    for area in BALANCING_AREAS:
        primary = [r for code in primary_codes for r in raw[area, code]]
        # Generic publications can fill gaps, but cannot be added to split data.
        provisional = _select_activation_rows(primary, [], primary_codes)
        _, _, net = _activation_series(provisional)
        expected = int((end-start).total_seconds() / 900)
        fallback = []
        if len(net) < expected:
            fallback, status[area][fallback_code] = _query_aggregated_bids(fallback_code, start, end, area)
        else:
            status[area][fallback_code] = "not_needed"
        selected = _select_activation_rows(primary, fallback, primary_codes)
        up, down, net = _activation_series(selected)
        failed = any(v in ("error", "parse_error") for v in status[area].values())
        # A failed split source cannot be inferred to be zero.
        if failed: up, down, net = {}, {}, {}
        all_selected.extend(selected)
        per_area[area] = {"up": up, "down": down, "net": net,
                          "state": "error" if failed else "ok" if net else "partial" if selected else "no_data",
                          "selected_processes": sorted({c for r in selected for c in r["selected_processes"]})}
    up = add_series_complete(*(per_area[a]["up"] for a in BALANCING_AREAS))
    down = add_series_complete(*(per_area[a]["down"] for a in BALANCING_AREAS))
    net = subtract_series(up, down)
    state = "ok" if net else "partial" if any(v["net"] for v in per_area.values()) else "error" if any(v["state"] == "error" for v in per_area.values()) else "no_data"
    return {"up": up, "down": down, "net": net, "state": state, "areas": per_area, "sources": status}

# Balancing panel sources. The German TSOs publish the NRV-Saldo, activated
# aFRR/mFRR and their reBAP estimate (AEP-Schätzer) on netztransparenz.de a few
# minutes after each MTU (NRV ~7 min, AEP-Schätzer ~21 min, measured
# 30.11.2026), the settled values in batches about two weeks later. ENTSO-E
# republishes the same figures, later: A86 x 4 = -NRV-Saldo (30.11.2026: 96 of
# 96 MTUs, mean |diff| 1 MW), A85 = AEP-Schätzer (max 0.005 EUR/MWh) and the
# settled reBAP weeks after netztransparenz (10.11.2026 still the estimate on
# 01.12., off by up to 224 EUR/MWh). So netztransparenz is the source; the
# ENTSO-E documents (34 calls) are only the fallback without netztransparenz
# credentials or when its NRV-Saldo is missing.
QA_MIN_AGE_DAYS = 2  # settled files come ~2 weeks later; younger days have none to ask for


def _balancing_entsoe(start: datetime, end: datetime) -> dict[str, Any]:
    # Independent documents: fetched together, the part takes as long as the
    # slowest one (A24 aFRR, ~5-20 s) instead of the sum.
    with ThreadPoolExecutor(max_workers=4) as pool:
        fa = pool.submit(_fetch_activation_family, "aFRR", start, end)
        fm = pool.submit(_fetch_activation_family, "mFRR", start, end)
        fp = pool.submit(_query_balancing_doc_with_fallback, "A85", start, end)
        fv = pool.submit(_query_balancing_doc_with_fallback, "A86", start, end)
        return {"afrr": fa.result(), "mfrr": fm.result(), "a85": fp.result(), "a86": fv.result()}


def _ntp_fingerprint(ntp_data: dict[str, Any] | None) -> str | None:
    """What the panel shows from netztransparenz (values and states, not timings)."""
    if ntp_data is None:
        return None
    def canon(v: Any) -> Any:  # series {datetime: float}; rz is {area: series}
        if isinstance(v, dict):
            return sorted((k.isoformat() if isinstance(k, datetime) else str(k), canon(x)) for k, x in v.items())
        return v
    keys = ("nrv", "afrr_up", "afrr_down", "mfrr_up", "mfrr_down", "xb_up", "xb_down", "xm_up", "xm_down", "aep", "rebap_short",
            "rebap_long", "status", "quality", "aep_status", "rebap_status", "xb_status", "xm_status")
    return repr([(k, canon(ntp_data.get(k))) for k in keys])


Q15 = timedelta(minutes=15)
DA_ZONE = "DE_LU"
DA_LOCK = threading.Lock()
# Day-ahead prices are final once the whole day is out: a later failed
# fetch keeps the last complete set instead of dropping the line.
DA_LAST_GOOD: dict[str, dict[datetime, float]] = {}
DA_FAILED: dict[str, str] = {}        # day -> last failed status (no_data, error) until a fetch succeeds
EC_PRICE_URL = "https://api.energy-charts.info/price"


def parse_day_ahead_prices(content: bytes) -> dict[datetime, float]:
    """ENTSO-E A44 day-ahead prices in €/MWh per quarter-hour (UTC).

    DE-LU carries two sequences: 1 is the coupled day-ahead auction (SDAC,
    EPEX/Nord Pool; on 15.10.2026 equal to netztransparenz's
    'Spotmarktpreise' in 96 of 96 quarter-hours), 2 is a different auction
    (2 of 96 equal). Only sequence 1, or a series without one, counts.
    Hourly prices (before 1.10.2025) hold for their four quarter-hours.
    """
    by_seq: dict[str, dict[datetime, float]] = {}
    for doc in xml_documents(content):
        root = ET.fromstring(doc)
        for ts in elements(root, "timeseries"):
            if (text_of(ts, "contract_MarketAgreement.type") or "A01") != "A01":
                continue
            seq = text_of(ts, "classificationSequence_AttributeInstanceComponent.position") or "1"
            compressed = text_of(ts, "curveType") == "A03"
            out = by_seq.setdefault(seq, {})
            for period in elements(ts, "period"):
                start_txt, end_txt = text_of(period, "start"), text_of(period, "end")
                if not start_txt or not end_txt:
                    continue
                pstart, pend = parse_dt(start_txt), parse_dt(end_txt)
                step = parse_iso_duration(text_of(period, "resolution"))
                pts = []
                for point in elements(period, "point"):
                    try:
                        pts.append((int(text_of(point, "position")), float(text_of(point, "price.amount"))))
                    except (TypeError, ValueError):
                        continue
                pts.sort()
                for i, (pos, value) in enumerate(pts):
                    a = pstart + (pos - 1) * step
                    # A03: a value holds until the next position (or the period end).
                    b = (pstart + (pts[i + 1][0] - 1) * step if i + 1 < len(pts) else pend) if compressed else a + step
                    t = a
                    while t < min(b, pend):
                        out[t.astimezone(UTC)] = value
                        t += Q15
    return by_seq.get("1", {})


def energy_charts_day_ahead(start: datetime, end: datetime) -> dict[datetime, float]:
    """The same SDAC day-ahead prices (DE-LU) from Energy-Charts (Fraunhofer ISE; data
    Bundesnetzagentur | SMARD.de, CC BY 4.0). Only the fallback when ENTSO-E has none
    for a day: the Transparency Platform misses whole days now and then."""
    fmt = "%Y-%m-%dT%H:%MZ"
    r = SESSION.get(EC_PRICE_URL, params={"bzn": "DE-LU", "start": start.astimezone(UTC).strftime(fmt),
                                          "end": end.astimezone(UTC).strftime(fmt)}, timeout=HTTP_TIMEOUT)
    r.raise_for_status()
    j = r.json()
    out = {}
    for ts, v in zip(j.get("unix_seconds") or [], j.get("price") or []):
        t = datetime.fromtimestamp(int(ts), UTC)
        if v is not None and start <= t < end:
            out[t] = float(v)
    return out


def day_ahead_prices(d: Date, start: datetime, end: datetime, fetch: bool = True) -> tuple[dict[datetime, float], str]:
    """Day-ahead prices of one delivery day and their status (ok, partial,
    no_data, error; 'fallback': from Energy-Charts because ENTSO-E has none;
    'pending' with fetch=False and nothing fetched yet).
    Published at about 13:00 the day before and final, so a complete day is
    kept 6 h, and after a failed fetch the last complete set stays. Missing
    or failed without one: retried after 1 min (01.12.2026: one failed fetch
    after a deploy left the line out for 15 min); a complete day from the
    fallback is kept 10 min, then ENTSO-E is asked again. Today's prices are
    fetched by the refresher's slow lane; the minute-by-minute balancing
    build only reads the cache (fetch=False), so a slow ENTSO-E (30 s on
    01.12.2026) never holds up the system balance. A failure stays visible
    between fetches (DA_FAILED), so the panel shows it instead of nothing."""
    key = cache_key("da_prices", d)
    hit = CACHE.get(key)
    if hit is not None or not fetch:
        return hit if hit is not None else ({}, DA_FAILED.get(d.isoformat(), "pending"))
    with DA_LOCK:
        hit = CACHE.get(key)
        if hit is not None:
            return hit
        eic = AREAS[DA_ZONE]
        n = int((end - start) / Q15)
        try:
            raw = parse_day_ahead_prices(entsoe_request({"documentType": "A44", "in_Domain": eic, "out_Domain": eic}, start, end))
            prices = {t: v for t, v in raw.items() if start <= t < end}
            status = "ok" if len(prices) == n else "partial" if prices else "no_data"
        except LookupError:
            prices, status = {}, "no_data"
        except Exception as e:  # never break the balancing panel over a missing reference line
            LOG.warning("day-ahead prices %s: %s", d, e)
            prices, status = {}, "error"
        if status == "ok":
            DA_LAST_GOOD[d.isoformat()] = prices
            if len(DA_LAST_GOOD) > 40:
                DA_LAST_GOOD.pop(min(DA_LAST_GOOD))
        elif d.isoformat() in DA_LAST_GOOD:
            prices, status = DA_LAST_GOOD[d.isoformat()], "ok"
            return CACHE.set(key, (prices, status), 300)   # final prices: keep them, try again later
        elif API_KEY:                       # a configured desk only (no key: demo and tests, no network)
            try:
                fb = energy_charts_day_ahead(start, end)
            except Exception as e:
                LOG.warning("day-ahead prices %s from Energy-Charts: %s", d, e)
                fb = {}
            if len(fb) == n:
                LOG.info("day-ahead prices %s: ENTSO-E %s, taken from Energy-Charts", d, status)
                prices, status = fb, "fallback"
        if status in ("ok", "fallback", "partial"):
            DA_FAILED.pop(d.isoformat(), None)
        else:
            DA_FAILED[d.isoformat()] = status
            if len(DA_FAILED) > 40:
                DA_FAILED.pop(min(DA_FAILED))
        ttl = ttl_for(d, 6 * 3600) if status == "ok" else 600 if status == "fallback" else 60
        return CACHE.set(key, (prices, status), ttl)


def with_day_ahead(panel: dict[str, Any], d: Date, start: datetime, end: datetime, fetch: bool = True) -> dict[str, Any]:
    """Adds the day-ahead price (DE-LU) to a balancing panel: a series, KPIs
    at the reBAP's quarter-hour (so reBAP - DA compares the same MTU) and a
    source entry. The panel's own data and quality are untouched."""
    prices, status = day_ahead_prices(d, start, end, fetch)
    line = {**evening_prices(d, fetch), **prices}
    k = panel.setdefault("kpi", {})
    panel.setdefault("series", {})["Day-ahead price"] = as_points(line)
    t_ref = parse_dt(k["price_as_of"]).astimezone(UTC) if k.get("price_as_of") else None
    da_ref = line.get(t_ref) if t_ref else None
    rebap = k.get("imbalance_price_eur_mwh")
    k.update({
        "da_price_eur_mwh": da_ref, "da_as_of": t_ref.isoformat() if da_ref is not None else None,
        "rebap_minus_da_eur_mwh": round(rebap - da_ref, 2) if rebap is not None and da_ref is not None else None,
        "da_day_avg_eur_mwh": round(statistics.mean(prices.values()), 2) if prices else None,
        "da_day_max_eur_mwh": round(max(prices.values()), 2) if prices else None,
        "da_day_min_eur_mwh": round(min(prices.values()), 2) if prices else None,
    })
    if status == "fallback":
        panel.setdefault("sources", {})["DA_EC"] = {
            "state": "fallback", "scope": "DE-LU",
            "label": "Energy-Charts day-ahead prices (SDAC, DE-LU; Bundesnetzagentur | SMARD.de, CC BY 4.0), ENTSO-E has none"}
    elif status != "pending":
        panel.setdefault("sources", {})["DA"] = {"state": status, "label": "ENTSO-E day-ahead prices (A44, DE-LU, SDAC)", "scope": "DE-LU"}
    return show_window(panel, d)


def evening_prices(d: Date, fetch: bool) -> dict[datetime, float]:
    """Day-ahead prices of the evening before, while the charts show it."""
    t0, before = shown_from(d), day_bounds((d - timedelta(days=1)).isoformat())
    return since(day_ahead_prices(before[2], before[0], before[1], fetch)[0], t0) if t0 < before[1] else {}


def refresh_day_ahead() -> None:
    """Refresher job (slow lane): keeps today's day-ahead prices cached, at
    night also yesterday's and shortly before midnight tomorrow's."""
    today = datetime.now(BERLIN).date()
    for d in (today, today + timedelta(days=1)):
        if is_live(d):
            start, end, _ = day_bounds(d.isoformat())
            day_ahead_prices(d, start, end)
            evening_prices(d, True)


# --- Live system state: minute NRV balance and the TSOs' NRV traffic light ---
#
# netztransparenz publishes the German NRV balance per minute with about 2 min
# delay, values inside ±500 MW only as "-", and the NRV traffic light (Ampel)
# every minute. The live box shows the hour up to now minute by minute, where
# the published minutes end, and the current Ampel.
#
# The direction model below (probability that the next tradable quarter-hour is
# short) is not shown on the page: across all quarter-hours it beat "always
# short" only by 63 % to 59 % in the backtest, and in early December the system
# was short in 76 % of the quarter-hours, a regime it was not trained on. It is
# kept for evaluation (nrv_track, scripts/nrv_direction_fit.py) and returns
# only if it clearly beats the hour-of-day base rate and persistence.
NRV_MODEL = json.loads((Path(__file__).parent / "nrv_direction.json").read_text())
NRV_GATE = timedelta(minutes=5)            # intraday gate closure within a control area
NRV_LIVE_KEY = "nrvlive:v3"
NRV_TRACK_DAYS = 7
# End of the training period (last day, UTC): the hit rate starts after it.
NRV_TRAINED_UNTIL = datetime.strptime(NRV_MODEL["trained"]["to"], "%d.%m.%Y").replace(tzinfo=UTC) + timedelta(days=1)
MIN1 = timedelta(minutes=1)


def nrv_features(minutes: dict[datetime, Any], newest_end: datetime, target: datetime) -> list[float] | None:
    """Features of the model: the last 10 published minutes before newest_end."""
    win = [minutes.get(newest_end - (j + 1) * MIN1) for j in range(10)]
    if any(v is None for v in win):
        return None
    num = [0.0 if v == ntp.DEADBAND else float(v) for v in win]
    up3 = sum(1 for v in win[:3] if v != ntp.DEADBAND and v > 0)
    dn3 = sum(1 for v in win[:3] if v != ntp.DEADBAND and v < 0)
    h = target.hour + target.minute / 60      # UTC, as in the fit
    return [1.0, num[0] / 500, sum(num[:3]) / 1500, sum(num) / 5000, float(up3 - dn3),
            *(1.0 * (target.minute // 15 == j) for j in range(1, 4)),
            math.sin(2 * math.pi * h / 24), math.cos(2 * math.pi * h / 24)]


def nrv_direction(minutes: dict[datetime, Any], newest_end: datetime, target: datetime) -> dict[str, Any]:
    """Probability that the system is short in [target, target+15 min)."""
    k = int((target - newest_end).total_seconds() // 60)
    model = NRV_MODEL["models"].get(str(min(max(k, 7), 99)))
    if model is None:
        return {"k": k, "p_short": None, "signal": None, "reason": "early"}
    x = nrv_features(minutes, newest_end, target)
    if x is None:
        return {"k": k, "p_short": None, "signal": None, "reason": "gaps"}
    z = sum(w * v for w, v in zip(model["w"], x))
    p = 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))
    thr = NRV_MODEL["threshold"]
    return {"k": k, "p_short": round(p, 3), "signal": "short" if p >= thr else "long" if p <= 1 - thr else None,
            "reason": None, "backtest": {"coverage": model["coverage"], "hit": model["hit"]}}


def _floor15(t: datetime) -> datetime:
    return t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0)


LIVE_WINDOW = timedelta(hours=1)           # the hour up to now
AMPEL_LEVELS = ("blue", "green", "yellow", "red")
AMPEL_STALE = timedelta(minutes=10)
# Query end for the live calls. On 03.12.2026 netztransparenz answered some
# TrafficLight calls with the requested window shifted one hour back (the
# times read as Berlin time), so the newest hour was missing. Asking up to an
# hour ahead covers the newest minutes either way; extra minutes are ignored.
LIVE_FETCH_AHEAD = timedelta(minutes=65)
# Minute values appear in the API 104 to 150 s after the minute ends (measured
# 04.12.2026, mostly 120-125 s), the same time as on netztransparenz.de. The
# refresher asks for the next minute from 110 s on, every 5 s until it is there,
# and at least every 30 s; the page waits on /api/nrv-live (long poll) and
# gets it as soon as the server has it.
NRV_PUBLISH_LAG = timedelta(seconds=110)
LIVE_POLL_SECONDS = 5
LIVE_MAX_AGE_SECONDS = 30
LIVE_WAIT_SECONDS = 25


def ampel_state(value: str | None) -> dict[str, Any] | None:
    """Ampel value as published (BLUE, GREEN_POS, YELLOW_NEG, ...) -> level and
    side. POS is a deficit (NRV > 0, system short), NEG a surplus (long)."""
    v = (value or "").strip().upper()
    level = v.split("_")[0].lower()
    if level not in AMPEL_LEVELS:
        return None
    return {"level": level, "side": "short" if v.endswith("_POS") else "long" if v.endswith("_NEG") else None, "value": v}


def live_ampel(lights: dict[datetime, str], now: datetime) -> dict[str, Any] | None:
    """Newest valid Ampel minute and since when it has held that value."""
    valid = sorted((t, v) for t, v in lights.items() if ampel_state(v) and t < now)
    if not valid:
        return None
    t, v = valid[-1]
    since, bounded = t, False
    for u, w in reversed(valid):
        if w != v or since - u > MIN1:
            bounded = True
            break
        since = u
    end = t + MIN1
    # since_open: the value held through the whole fetched window, so it began at `since` or earlier.
    return {**ampel_state(v), "minute_end": end.astimezone(BERLIN).isoformat(), "since": since.astimezone(BERLIN).isoformat(),
            "since_open": not bounded, "delay_s": int((now - end).total_seconds()), "stale": now - end > AMPEL_STALE}


def build_nrv_live(now: datetime | None = None, minutes: dict[datetime, Any] | None = None,
                   lights: dict[datetime, str] | None = None) -> dict[str, Any]:
    now = (now or datetime.now(UTC)).astimezone(UTC)
    current = now.replace(second=0, microsecond=0)   # the running minute, never published yet
    start = current - LIVE_WINDOW
    base = {"updated": datetime.now(BERLIN).isoformat(timespec="seconds"), "now": now.astimezone(BERLIN).isoformat(),
            "date": now.astimezone(BERLIN).date().isoformat()}
    if not ntp.configured():
        return {**base, "status": "disabled"}
    session = requests.Session()
    if minutes is None:
        try:
            minutes = ntp.fetch_minutes(start, now + LIVE_FETCH_AHEAD, session)
        except Exception as e:
            LOG.warning("nrv live: %s", e)
            return {**base, "status": "error", "error": str(e)[:200]}
    if lights is None:
        try:                                 # the Ampel is extra: without it the minutes still show
            lights = ntp.fetch_traffic_light(now - timedelta(hours=2), now + LIVE_FETCH_AHEAD, session)
        except Exception as e:
            LOG.warning("nrv traffic light: %s", e)
            lights = {}
    ampel = live_ampel(lights, now)
    known = [t for t, v in minutes.items() if v is not None and start <= t < current]
    if not known:
        return {**base, "status": "no_data", "ampel": ampel}
    # Published up to newest_end: every minute before it is there (a value or
    # "-"), except the ones counted as missing; none after it yet.
    newest_end = max(known) + MIN1
    cells = []
    t = start
    while t <= current:
        v = minutes.get(t)
        state = ("pending" if t >= newest_end else "missing") if v is None else \
            "deadband" if v == ntp.DEADBAND else "short" if v > 0 else "long"
        cells.append({"t": t.astimezone(BERLIN).isoformat(), "v": None if v in (None, ntp.DEADBAND) else round(v), "state": state})
        t += MIN1
    return {**base, "status": "ok", "start": start.astimezone(BERLIN).isoformat(),
            "newest_minute_end": newest_end.astimezone(BERLIN).isoformat(), "delay_s": int((now - newest_end).total_seconds()),
            "missing": sum(c["state"] == "missing" for c in cells), "minutes": cells, "ampel": ampel}


def live_mark(payload: dict[str, Any] | None) -> str:
    """What the page has seen: changes only with new minutes, a new Ampel minute or a status change."""
    if not payload:
        return ""
    a = payload.get("ampel") or {}
    return "|".join(str(x) for x in (payload.get("status"), payload.get("newest_minute_end"), a.get("minute_end"), a.get("value"), a.get("stale")))


_LIVE_RAW: dict[str, Any] = {"minutes": None, "lights": None, "m_at": -1e9, "a_at": -1e9, "error": None}


def refresh_nrv_live(now: datetime | None = None, mono: float | None = None) -> bool:
    """Called every second by the live lane; asks netztransparenz only when
    something is due: the minutes from 110 s after the next minute should have
    ended (every 5 s until it is there) or after 30 s, the Ampel every 30 s or
    when it is behind the minutes (every 5 s)."""
    if not ntp.configured():
        CACHE.set(NRV_LIVE_KEY, build_nrv_live(now), 120)
        return False
    now = (now or datetime.now(UTC)).astimezone(UTC)
    mono = time.monotonic() if mono is None else mono
    raw = _LIVE_RAW
    newest = max((t for t, v in (raw["minutes"] or {}).items() if v is not None), default=None)
    since_m, since_a = mono - raw["m_at"], mono - raw["a_at"]
    # Fast polling only while the next minute is up to 2 min late; beyond that
    # (an upstream stall) every 30 s, so a long gap costs no more calls.
    late = None if newest is None else now - (newest + 2 * MIN1 + NRV_PUBLISH_LAG)
    need_m = raw["minutes"] is None or since_m >= LIVE_MAX_AGE_SECONDS or \
        (since_m >= LIVE_POLL_SECONDS and late is not None and timedelta(0) <= late < 2 * MIN1)
    a_last = max((t for t, v in (raw["lights"] or {}).items() if ampel_state(v)), default=None)
    need_a = raw["lights"] is None or since_a >= LIVE_MAX_AGE_SECONDS or \
        (since_a >= LIVE_POLL_SECONDS and newest is not None and a_last is not None and newest - 3 * MIN1 <= a_last < newest)
    if not (need_m or need_a):
        return False
    session = requests.Session()
    if need_m:
        raw["m_at"] = mono
        try:
            current = now.replace(second=0, microsecond=0)
            raw["minutes"] = ntp.fetch_minutes(current - LIVE_WINDOW, now + LIVE_FETCH_AHEAD, session)
            raw["error"] = None
        except Exception as e:
            LOG.warning("nrv live: %s", e)
            raw["error"] = str(e)[:200]
    if need_a:
        raw["a_at"] = mono
        try:
            raw["lights"] = ntp.fetch_traffic_light(now - timedelta(hours=2), now + LIVE_FETCH_AHEAD, session)
        except Exception as e:
            LOG.warning("nrv traffic light: %s", e)
    if raw["minutes"] is None:
        payload = {**build_nrv_live(now, {}, raw["lights"] or {}), "status": "error", "error": raw["error"]}
    else:
        payload = build_nrv_live(now, raw["minutes"], raw["lights"] or {})
    payload["mark"] = live_mark(payload)
    before = CACHE.get_stale(NRV_LIVE_KEY, 300)
    CACHE.set(NRV_LIVE_KEY, payload, 120)
    return live_mark(before) != payload["mark"]


def nrv_track(now: datetime | None = None, minutes: dict | None = None, qh: dict | None = None) -> dict[str, Any] | None:
    """Hit rate over the last 7 days of what the box showed at gate closure:
    the forecast with the minutes published 2 min before it (k = 7), against
    the operational quarter-hour NRV balance. Only quarter-hours after the
    training period count; inside it the model would be graded on its own
    training data."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    start = max(_floor15(now) - timedelta(days=NRV_TRACK_DAYS), NRV_TRAINED_UNTIL)
    if start >= now - timedelta(minutes=15):
        return None
    if minutes is None or qh is None:
        s = requests.Session()
        minutes = {}
        a = start - timedelta(minutes=30)
        while a < now:                       # 4 days per call
            minutes.update(ntp.fetch_minutes(a, min(a + timedelta(days=4), now), s))
            a += timedelta(days=4)
        qh = ntp._column(ntp._rows(s, "NrvSaldo/NRVSaldo/Betrieblich", start, now, {}), "Deutschland", "NRV-Saldo")
    n = signals = hits = short = 0
    t = start
    while t + timedelta(minutes=15) <= now:
        y = qh.get(t)
        if y is not None:
            r = nrv_direction(minutes, t - timedelta(minutes=7), t)
            if r["p_short"] is not None:
                n += 1
                short += y > 0
                if r["signal"]:
                    signals += 1
                    hits += (r["signal"] == "short") == (y > 0)
        t += timedelta(minutes=15)
    if not n:
        return None
    return {"days": NRV_TRACK_DAYS, "since": start.astimezone(BERLIN).isoformat(timespec="minutes"), "quarter_hours": n, "signals": signals, "hits": hits,
            "hit_rate": round(hits / signals, 3) if signals else None, "coverage": round(signals / n, 3),
            "share_short": round(short / n, 3), "until": now.astimezone(BERLIN).isoformat(timespec="minutes")}


def _balancing(d: Date, start: datetime, end: datetime) -> tuple[dict[str, Any], str | None]:
    """The panel and the fingerprint of its netztransparenz data (None: ENTSO-E)."""
    # Today with the refresher running: its slow lane fetches the day-ahead prices.
    fetch = not (REFRESHER.running and d == datetime.now(BERLIN).date())
    if ntp.configured():
        today = datetime.now(BERLIN).date()
        nd = ntp.fetch_block(window_start(d), end, quality_assured=(today - d).days >= QA_MIN_AGE_DAYS)
        if nd["status"].get("nrv") == "ok":
            return with_day_ahead(build_balancing_ntp(d, start, end, nd), d, start, end, fetch), _ntp_fingerprint(nd)
        LOG.warning("balancing %s: netztransparenz without NRV-Saldo (%s); ENTSO-E fallback", d, nd["status"])
        # The fallback still uses whatever netztransparenz delivered (e.g. aFRR/mFRR).
        return with_day_ahead(build_balancing(d, start, end, _balancing_entsoe(start, end), nd), d, start, end, fetch), None
    return with_day_ahead(build_balancing(d, start, end, _balancing_entsoe(start, end), None), d, start, end, fetch), None


def fetch_balancing(day: str | None, force: bool = False) -> dict[str, Any]:
    start, end, d = day_bounds(day)
    return cached(cache_key("balancing", d), ttl_for(d, max(CACHE_SECONDS, 600)), force, lambda: _balancing(d, start, end)[0])


BALANCING_STATE: dict[str, Any] = {"fp": None, "day": None, "fallback_at": None}  # fallback_at: monotonic s, None = never
BALANCING_FALLBACK_SECONDS = int(os.getenv("REFRESH_BALANCING_SECONDS", "180"))


def refresh_balancing() -> bool:
    """Today's balancing panel for the background refresher; True if rebuilt.

    With netztransparenz this runs every minute (4 small calls) and stores a
    new panel only when netztransparenz has new values, so browsers do not
    reload an unchanged panel. The ENTSO-E fallback (34 calls) runs at most
    every REFRESH_BALANCING_SECONDS.
    """
    start, end, d = day_bounds(None)
    key, ttl = cache_key("balancing", d), ttl_for(d, max(CACHE_SECONDS, 600))
    if BALANCING_STATE["day"] != d.isoformat():
        BALANCING_STATE.update(fp=None, day=d.isoformat(), fallback_at=None)
    nd = None
    if ntp.configured():
        nd = ntp.fetch_block(window_start(d), end)
        if nd["status"].get("nrv") == "ok":
            # A day-ahead price that arrives later (fetch failed) is news too.
            da, da_status = day_ahead_prices(d, start, end, fetch=False)
            fp = f"{_ntp_fingerprint(nd)}|da={len(da)}:{da_status}|{shown_from(d)}:{len(evening_prices(d, False))}"
            if fp == BALANCING_STATE["fp"] and CACHE.get_stale(key, STALE_MAX_SECONDS) is not None:
                return False
            CACHE.set(key, with_day_ahead(build_balancing_ntp(d, start, end, nd), d, start, end, fetch=False), ttl)
            BALANCING_STATE["fp"] = fp
            return True
        # monotonic() counts from boot and can be small on a fresh machine: no 0.0 sentinel
        last = BALANCING_STATE["fallback_at"]
        if last is not None and time.monotonic() - last < BALANCING_FALLBACK_SECONDS:
            return False
        LOG.warning("balancing: netztransparenz without NRV-Saldo (%s); ENTSO-E fallback", nd["status"])
    BALANCING_STATE.update(fp=None, fallback_at=time.monotonic())
    CACHE.set(key, with_day_ahead(build_balancing(d, start, end, _balancing_entsoe(start, end), nd), d, start, end, fetch=False), ttl)
    return True


def build_balancing_ntp(d: Date, start: datetime, end: datetime, nd: dict[str, Any]) -> dict[str, Any]:
    """Balancing panel from netztransparenz alone (no ENTSO-E)."""
    clip = lambda s: {t: v for t, v in (s or {}).items() if t < end}
    nrv = clip(nd["nrv"])
    balance = {t: -v for t, v in nrv.items()}  # MW, + = system long (Überdeckung)
    afrr = subtract_series(clip(nd["afrr_up"]), clip(nd["afrr_down"]))
    mfrr = subtract_series(clip(nd["mfrr_up"]), clip(nd["mfrr_down"]))
    xb = cross_border(clip(nd.get("xb_up")), clip(nd.get("xb_down")), clip(nd.get("xm_up")), clip(nd.get("xm_down")))
    aep, settled_short, settled_long = clip(nd.get("aep")), clip(nd.get("rebap_short")), clip(nd.get("rebap_long"))
    dual = any(abs(settled_short[t] - settled_long[t]) > 1e-6 for t in set(settled_short) & set(settled_long))
    if dual:
        price_single, price_short, price_long = {}, {**aep, **settled_short}, {**aep, **settled_long}
    else:
        price_single, price_short, price_long = {**aep, **settled_short}, {}, {}
    price_all = price_single or price_short
    price_day = since(price_all, start)
    price_mode = "dual" if dual else "single" if price_single else "none"
    settled = set(settled_short) | set(settled_long)
    price_status = None if not price_all else "final" if set(price_all) <= settled else "mixed" if settled & set(price_all) else "preliminary"
    balance_status = {"final": "final", "mixed": "mixed", "operational": "preliminary"}.get(nd.get("quality", {}).get("nrv"))
    nowp = latest_point(balance)
    state = ("surplus" if nowp[1] > 0 else "deficit" if nowp[1] < 0 else "balanced") if nowp else None
    one_hour = trailing_mean(balance, nowp[0]) if nowp else None
    nrvp, pricep = latest_point(nrv), latest_point(price_all)

    def latest_val(ss: dict[datetime, float]) -> float | None:
        pp = latest_point(ss); return round(pp[1], 3) if pp else None

    st = nd["status"]
    ntp_state = "ok" if all(v == "ok" for v in st.values()) else "partial" if any(v == "ok" for v in st.values()) else "error"
    values = [p for p in (nrvp, latest_point(afrr), latest_point(mfrr), pricep) if p]
    freshest = max(values, key=lambda p: p[0]) if values else None
    return {
        "date": d.isoformat(), "updated": datetime.now(BERLIN).isoformat(), "mode": "ntp",
        "series": {
            "System balance MW": as_points(balance),
            "Imbalance price": as_points(price_single), "Imbalance price long": as_points(price_long), "Imbalance price short": as_points(price_short),
            "NRV-Saldo": as_points(nrv), "aFRR net DE": as_points(afrr), "mFRR net DE": as_points(mfrr),
            "Across borders": as_points(xb),
            "aFRR across borders": as_points(subtract_series(clip(nd.get("xb_up")), clip(nd.get("xb_down")))),
            "mFRR across borders": as_points(subtract_series(clip(nd.get("xm_up")), clip(nd.get("xm_down")))),
        },
        "kpi": {
            "imbalance_state": state, "imbalance_status": balance_status, "price_status": price_status,
            "imbalance_1h_avg_mw": round(one_hour, 1) if one_hour is not None else None,
            "imbalance_1h_as_of": nowp[0].isoformat() if nowp else None,
            "system_now_mw": round(nowp[1], 1) if nowp else None, "system_now_state": state,
            "system_now_as_of": nowp[0].isoformat() if nowp else None,
            "system_now_source": "NRV-Saldo (netztransparenz.de)" if nowp else None,
            "system_now_changes": change_windows(balance),
            "as_of": nowp[0].isoformat() if nowp else None, "basis": "-NRV-Saldo (netztransparenz.de)",
            "changes": change_windows(balance),
            "afrr_de_mw": latest_val(afrr), "mfrr_de_mw": latest_val(mfrr),
            "activation_source": "netztransparenz.de (German block, all 4 TSOs)" if afrr else None,
            "afrr_partial_mw": None, "afrr_missing_areas": [], "mfrr_partial_mw": None, "mfrr_missing_areas": [],
            "nrv_saldo_mw": round(nrvp[1], 1) if nrvp else None, "nrv_as_of": nrvp[0].isoformat() if nrvp else None,
            "nrv_state": ("deficit" if nrvp[1] > 0 else "surplus" if nrvp[1] < 0 else "balanced") if nrvp else None,
            "price_mode": price_mode,
            "price_source": ("reBAP (settled, netztransparenz.de)" if pricep[0] in settled else "AEP-Schätzer (netztransparenz.de)") if pricep else None,
            "imbalance_price_eur_mwh": latest_val(price_single),
            "imbalance_price_long_eur_mwh": latest_val(price_long), "imbalance_price_short_eur_mwh": latest_val(price_short),
            "price_as_of": pricep[0].isoformat() if pricep else None,
            "day_avg_price_eur_mwh": round(statistics.mean(price_day.values()), 2) if price_day else None,
            "day_max_price_eur_mwh": round(max(price_day.values()), 2) if price_day else None,
            "day_min_price_eur_mwh": round(min(price_day.values()), 2) if price_day else None,
        },
        "freshness": {
            "latest_through": freshest[0].isoformat() if freshest else None,
            "activation_through": latest_timestamp(afrr), "volume_through": latest_timestamp(nrv),
            "price_through": latest_timestamp(price_all), "nrv_through": latest_timestamp(nrv),
        },
        "sources": {"NTP": {"state": ntp_state, "label": "netztransparenz.de NRV-Saldo, aFRR/mFRR, reBAP", "scope": "German control block",
                            "detail": st, "quality": nd.get("quality", {}), "aep_schaetzer": nd.get("aep_status"),
                            "rebap_settled": nd.get("rebap_status"), "diag": nd.get("diag", {})}},
        "note": "System balance = -NRV-Saldo (MW, + = long). Operational ('betrieblich') values are replaced per MTU by settled ('qualitaetsgesichert') ones, published about two weeks later. reBAP: the TSOs' estimate (AEP-Schaetzer) until the settled reBAP is out. Source: netztransparenz.de; ENTSO-E (A85/A86/A24) only as fallback.",
    }


def build_balancing(d: Date, start: datetime, end: datetime, parts: dict[str, Any],
                    ntp_data: dict[str, Any] | None) -> dict[str, Any]:
    afrr, mfrr = parts["afrr"], parts["mfrr"]
    price_rows_raw, a85_status, a85_scope = parts["a85"]
    volume_rows_raw, a86_status, a86_scope = parts["a86"]
    afrr_up, afrr_down, afrr_net = afrr["up"], afrr["down"], afrr["net"]
    mfrr_up, mfrr_down, mfrr_net = mfrr["up"], mfrr["down"], mfrr["net"]
    afrr_state, mfrr_state = afrr["state"], mfrr["state"]
    activation_net = add_series_complete(afrr_net, mfrr_net)

    # A partial subset of the four German control areas is diagnostic data,
    # not a Germany-wide total/price. Suppress the numeric series unless an
    # aggregate DE-LU/DE fallback was available.
    price_partial = a85_scope.endswith("(partial)")
    volume_partial = a86_scope.endswith("(partial)")
    price_rows = [] if price_partial else latest_revision_rows(price_rows_raw, ("source_area", "category", "ts"))
    # Direction is NOT part of the revision identity: the newest revision of
    # an MTU replaces all older directions (see latest_revision_groups).
    volume_rows = [] if volume_partial else latest_revision_groups(volume_rows_raw, ("source_area", "business", "ts"))
    if a85_scope == "German control areas":
        times = set.intersection(*({r["ts"] for r in price_rows if r.get("source_area") == a} for a in BALANCING_AREAS))
        price_rows = [r for r in price_rows if r["ts"] in times]
    a86_ignored: dict[str, dict[str, list[str]]] = {}
    per_area: dict[str, dict[datetime, float]] = {}
    if a86_scope == "German control areas":
        for a in BALANCING_AREAS:
            per_area[a], ignored = imbalance_volume_series([r for r in volume_rows if r.get("source_area") == a])
            if ignored:
                a86_ignored[a] = ignored
        imbalance_volume = add_series_complete(*(per_area[a] for a in BALANCING_AREAS))
    else:
        imbalance_volume, ignored = imbalance_volume_series(volume_rows)
        if ignored:
            a86_ignored[a86_scope] = ignored
    if a86_ignored:
        LOG.warning("A86: ignored unexpected codes %s", a86_ignored)
    categories = {r.get("category") for r in price_rows}
    price_long = mean_series(price_rows, "A04") if "A04" in categories else {}
    price_short = mean_series(price_rows, "A05") if "A05" in categories else {}
    uncategorized_rows = [r for r in price_rows if not r.get("category")]
    price_single = mean_series(uncategorized_rows) if uncategorized_rows else {}

    # Germany settles imbalance at one price (reBAP). When the A04/A05
    # categories are identical at every MTU, show one line, not two.
    common_price_t = set(price_long) & set(price_short)
    if not price_single and common_price_t and all(abs(price_long[t] - price_short[t]) < 1e-6 for t in common_price_t) \
            and set(price_long) == set(price_short):
        price_single = dict(price_long)
        price_mode = "single"
    else:
        price_mode = "single" if price_single else "dual" if (price_long or price_short) else "none"

    # D > 0 surplus (long), D < 0 deficit (short); DDD v3r4 17.1.H, and
    # cross-checked live against aFRR direction and NRV-Saldo.
    ivp = latest_point(imbalance_volume)
    imbalance_state = None
    if ivp:
        imbalance_state = "surplus" if ivp[1] > 0 else "deficit" if ivp[1] < 0 else "balanced"
    # Preliminary extension of the A86 sum from netztransparenz: per area
    # from RZ-Saldo (needs A86 per control area), else from NRV-Saldo.
    imbalance_nowcast_series: dict[datetime, float] = {}
    if NTP_IMBALANCE_NOWCAST and ntp_data:
        rz = ntp_data.get("rz") if a86_scope == "German control areas" else None
        nowcast = imbalance_nowcast(per_area, rz or {}, imbalance_volume, ntp_data.get("nrv") or {})
        imbalance_nowcast_series = {t: v for t, v in nowcast.items() if t < end}
    imbalance_combined = {**imbalance_volume, **imbalance_nowcast_series}
    combined_last = latest_point(imbalance_combined)
    imbalance_1h = trailing_mean(imbalance_combined, combined_last[0]) if combined_last else None
    # reBAP: A85 is the TSOs' AEP-Schätzer republished by ENTSO-E, at
    # times an hour late. MTUs after the last A85 value come straight from
    # netztransparenz (same figure, same status: an estimate).
    price_ntp: dict[datetime, float] = {}
    if ntp_data and ntp_data.get("aep") and price_mode in ("single", "none"):
        last_price = max(price_single) if price_single else None
        price_ntp = {t: v for t, v in ntp_data["aep"].items() if t < end and (last_price is None or t > last_price)}
        if price_ntp:
            price_single = {**price_single, **price_ntp}
            price_mode = "single"
    price_series_for_status = price_single or price_short or price_long
    price_point = latest_point(price_series_for_status)
    # Same-day reBAP/imbalance values are operational estimates; the settled
    # reBAP follows days to weeks later as quality-assured data
    # (netztransparenz.de). Only an explicit docStatus A02 counts as final.
    price_status = "preliminary" if price_point and price_point[0] in price_ntp else publication_status(price_rows, price_point[0] if price_point else None)
    volume_status = publication_status(volume_rows, ivp[0] if ivp else None)

    # Germany-wide activation from ENTSO-E needs all four LFAs. When one is
    # missing, expose the sum of the publishing areas explicitly labelled
    # as partial instead of showing nothing at all.
    def partial_family(fam: dict[str, Any]) -> dict[str, Any]:
        have = [a for a in BALANCING_AREAS if fam["areas"].get(a, {}).get("net")]
        missing = [a for a in BALANCING_AREAS if a not in have]
        net = add_series_complete(*(fam["areas"][a]["net"] for a in have)) if have else {}
        return {"net": net, "areas": have, "missing": missing}
    afrr_partial, mfrr_partial = partial_family(afrr), partial_family(mfrr)

    # Optional: complete German block data from netztransparenz.de.
    nrv = ntp_data["nrv"] if ntp_data else {}
    ntp_afrr_net = subtract_series(ntp_data["afrr_up"], ntp_data["afrr_down"]) if ntp_data else {}
    ntp_mfrr_net = subtract_series(ntp_data["mfrr_up"], ntp_data["mfrr_down"]) if ntp_data else {}
    ntp_xb = cross_border(ntp_data.get("xb_up"), ntp_data.get("xb_down"), ntp_data.get("xm_up"), ntp_data.get("xm_down")) if ntp_data else {}
    nrvp = latest_point(nrv)

    # "System now": A86 x 4 and -NRV-Saldo are the same quantity in MW
    # (live r = -0.993..-0.999 at lag 0), but netztransparenz publishes
    # ~10 min after the MTU while the A86 German sum waits for the slowest
    # TSO (~25-40 min). The headline therefore uses whichever is newer;
    # on a tie A86 (the balance by definition) wins.
    now_candidates = []
    if ivp:
        now_candidates.append((ivp[0], 1, ivp[1] * 4, "A86 (ENTSO-E)"))
    if nrvp:
        now_candidates.append((nrvp[0], 0, -nrvp[1], "NRV-Saldo (netztransparenz.de)"))
    system_now = max(now_candidates) if now_candidates else None
    if system_now and system_now[1] == 0:
        system_now_series = {t: -v for t, v in nrv.items()}
    else:
        system_now_series = {t: v * 4 for t, v in imbalance_volume.items()}

    def latest_val(ss: dict[datetime, float]) -> float | None:
        pp = latest_point(ss); return round(pp[1], 3) if pp else None
    def doc_state(rows: list[dict[str, Any]], statuses: dict[str, str], scope: str) -> str:
        if scope.endswith("(partial)"): return "partial"
        if rows: return "ok"
        if any(v == "error" for v in statuses.values()): return "error"
        return "no_data"

    freshness_candidates = [latest_point(activation_net), latest_point(afrr_net), latest_point(mfrr_net), latest_point(imbalance_volume), latest_point(price_single), latest_point(price_long), latest_point(price_short), nrvp]
    fresh = [p for p in freshness_candidates if p]
    freshest = max(fresh, key=lambda p:p[0]) if fresh else None
    activation_state = "ok" if activation_net else "partial" if (afrr_net or mfrr_net or afrr_partial["net"]) else "partial" if "partial" in (afrr_state, mfrr_state) else "error" if "error" in (afrr_state, mfrr_state) else "no_data"
    de_afrr = ntp_afrr_net or afrr_net
    de_mfrr = ntp_mfrr_net or mfrr_net
    activation_source = "netztransparenz.de (German block, all 4 TSOs)" if ntp_afrr_net else "ENTSO-E A24 (all 4 LFAs)" if afrr_net else "ENTSO-E A24 partial" if afrr_partial["net"] else None

    sources = {
        "12.3.E": {"state": activation_state, "label": "ENTSO-E activated balancing energy", "scope": "4 German LFA/SCA · A67/A68 aFRR · A60/A61 mFRR"},
        "A85": {"state": doc_state(price_rows_raw, a85_status, a85_scope), "label": "Imbalance price (reBAP)", "scope": a85_scope},
        "A86": {"state": doc_state(volume_rows_raw, a86_status, a86_scope), "label": "Total imbalance volume", "scope": a86_scope,
                **({"ignored": a86_ignored} if a86_ignored else {})},
    }
    if ntp_data is not None:
        st = ntp_data["status"]
        state = "ok" if all(v == "ok" for v in st.values()) else "partial" if any(v == "ok" for v in st.values()) else "error"
        sources["NTP"] = {"state": state, "label": "netztransparenz.de NRV-Saldo + aFRR/mFRR", "scope": "German control block", "detail": st, "diag": ntp_data.get("diag", {}),
                          "rz_saldo": ntp_data.get("rz_status", "not_requested"), "aep_schaetzer": ntp_data.get("aep_status", "no_data")}
    else:
        sources["NTP"] = {"state": "not_configured", "label": "netztransparenz.de", "scope": "set NTP_CLIENT_ID / NTP_CLIENT_SECRET"}

    return {
        "date": d.isoformat(), "updated": datetime.now(BERLIN).isoformat(),
        "series": {
            "aFRR activated up": as_points(afrr_up), "aFRR activated down": as_points(afrr_down), "aFRR net": as_points(afrr_net),
            "mFRR activated up": as_points(mfrr_up), "mFRR activated down": as_points(mfrr_down), "mFRR net": as_points(mfrr_net),
            "aFRR net partial": as_points(afrr_partial["net"]), "mFRR net partial": as_points(mfrr_partial["net"]),
            "Net activation": as_points(activation_net), "Net imbalance volume": as_points(imbalance_volume),
            "Net imbalance volume nowcast": as_points(imbalance_nowcast_series),
            "Imbalance price": as_points(price_single), "Imbalance price long": as_points(price_long), "Imbalance price short": as_points(price_short),
            "NRV-Saldo": as_points(nrv), "aFRR net DE": as_points(de_afrr), "mFRR net DE": as_points(de_mfrr),
            "Across borders": as_points(ntp_xb),
            "aFRR across borders": as_points(subtract_series(ntp_data.get("xb_up") or {}, ntp_data.get("xb_down") or {}) if ntp_data else {}),
            "mFRR across borders": as_points(subtract_series(ntp_data.get("xm_up") or {}, ntp_data.get("xm_down") or {}) if ntp_data else {}),
        },
        "kpi": {
            "imbalance_volume_mwh": round(ivp[1], 3) if ivp else None, "imbalance_state": imbalance_state,
            "imbalance_avg_mw": round(ivp[1] * 4, 1) if ivp else None,
            "imbalance_1h_avg_mw": round(imbalance_1h * 4, 1) if imbalance_1h is not None else None,
            "imbalance_1h_as_of": combined_last[0].isoformat() if combined_last else None,
            "imbalance_nowcast_points": len(imbalance_nowcast_series),
            "imbalance_nowcast_through": latest_timestamp(imbalance_nowcast_series),
            "imbalance_status": volume_status, "price_status": price_status,
            "system_now_mw": round(system_now[2], 1) if system_now else None,
            "system_now_state": (("surplus" if system_now[2] > 0 else "deficit" if system_now[2] < 0 else "balanced") if system_now else None),
            "system_now_as_of": system_now[0].isoformat() if system_now else None,
            "system_now_source": system_now[3] if system_now else None,
            "system_now_changes": change_windows(system_now_series) if system_now else {"d15_mw": None, "d30_mw": None, "d60_mw": None},
            "as_of": ivp[0].isoformat() if ivp else None, "basis": "A86 total imbalance volume",
            "changes": change_windows(imbalance_volume),
            "net_activation_mw": latest_val(activation_net), "afrr_net_mw": latest_val(afrr_net), "mfrr_net_mw": latest_val(mfrr_net),
            "afrr_de_mw": latest_val(de_afrr), "mfrr_de_mw": latest_val(de_mfrr), "activation_source": activation_source,
            "afrr_partial_mw": latest_val(afrr_partial["net"]), "afrr_partial_areas": afrr_partial["areas"], "afrr_missing_areas": afrr_partial["missing"],
            "mfrr_partial_mw": latest_val(mfrr_partial["net"]), "mfrr_missing_areas": mfrr_partial["missing"],
            "nrv_saldo_mw": round(nrvp[1], 1) if nrvp else None, "nrv_as_of": nrvp[0].isoformat() if nrvp else None,
            "nrv_state": ("deficit" if nrvp[1] > 0 else "surplus" if nrvp[1] < 0 else "balanced") if nrvp else None,
            "price_mode": price_mode,
            "price_ntp_points": len(price_ntp),
            "price_source": "AEP-Schätzer (netztransparenz.de)" if price_point and price_point[0] in price_ntp else "A85 (ENTSO-E)" if price_point else None,
            "imbalance_price_eur_mwh": latest_val(price_single),
            "imbalance_price_long_eur_mwh": latest_val(price_long), "imbalance_price_short_eur_mwh": latest_val(price_short),
            "price_as_of": latest_timestamp(price_single or price_short or price_long),
            "day_avg_price_eur_mwh": round(statistics.mean(price_single.values()), 2) if price_single else None,
            "day_max_price_eur_mwh": round(max(price_single.values()), 2) if price_single else None,
            "day_min_price_eur_mwh": round(min(price_single.values()), 2) if price_single else None,
        },
        "freshness": {
            "latest_through": freshest[0].isoformat() if freshest else None,
            "activation_through": latest_timestamp(de_afrr or afrr_partial["net"]),
            "volume_through": latest_timestamp(imbalance_volume),
            "price_through": latest_timestamp(price_single or price_short or price_long),
            "nrv_through": latest_timestamp(nrv),
        },
        "sources": sources,
        "activation_sources": {"aFRR": afrr["sources"], "mFRR": mfrr["sources"]},
        "activation_areas": {family: {area: {"state": v["state"], "selected_processes": v["selected_processes"],
            "up": as_points(v["up"]), "down": as_points(v["down"]), "net": as_points(v["net"])}
            for area, v in data["areas"].items()} for family, data in (("aFRR", afrr), ("mFRR", mfrr))},
        "note": "Imbalance: A86 businessType A19 (total imbalance volume D), MWh per 15 min; flowDirection A01 = surplus (+, long), A02 = deficit (-, short), A03 = balanced (0); unknown codes are dropped and listed under sources.A86.ignored. reBAP: A85; same-day values are preliminary (identical to the TSOs' AEP-Schaetzer on netztransparenz.de, checked 24.09.2026), final only if docStatus = A02. Germany-wide aFRR/mFRR comes from netztransparenz.de when configured; ENTSO-E A24 lacks Amprion, so its sum is shown only as an explicitly partial figure.",
    }

BACKGROUND_REFRESH = os.getenv("BACKGROUND_REFRESH", "1").strip().lower() not in ("0", "false", "no", "off")


class BackgroundRefresher:
    """Keeps today's panels warm so visitors never trigger the upstream fan-out.

    Three daemon threads ("lanes") each run their jobs one after another (each
    job still fans out its HTTP calls). The waiting is network time, not CPU:
    measured 30.11.2026, a full cycle took 4-6 min of ENTSO-E answers but under
    1 s of CPU. With one lane, the minute-fresh netztransparenz data queued
    behind 66 border calls; sharing a lane with renewables and load, it still
    waited up to a minute for slow ENTSO-E answers. So the balancing panel
    (netztransparenz, 4 small calls, every minute) has a lane of its own,
    renewables and load (6 ENTSO-E calls, every 2 min) the second, borders and
    outages the third. A failed job keeps the previous value (served stale for
    up to STALE_MAX_SECONDS) and is retried at its next slot.

    When only some of a panel's ENTSO-E answers failed (see Parts), the job runs
    again after RETRY_AFTER seconds and asks for the failed ones only. A run
    waits PANEL_WAIT seconds for answers; when late ones have come, it runs again.

    Shortly before midnight each ENTSO-E panel is built for the next day (at 23:45
    and once more from 23:56 on), so that the page has something to show at 00:00.
    """

    # (job, interval s); order within a lane is the run order.
    SCHEDULE: tuple[tuple[str, int], ...] = (
        # every minute from netztransparenz; without credentials from ENTSO-E (34 calls), every 3 min
        ("balancing", int(os.getenv("REFRESH_BALANCING_NTP_SECONDS", "60")) if ntp.configured()
         else int(os.getenv("REFRESH_BALANCING_SECONDS", "180"))),
        # Every minute: fixed documents come from the cache, so one run is 2 + 1
        # ENTSO-E calls in parallel (was 4 + 2 in a row every 2 minutes).
        ("renewables", int(os.getenv("REFRESH_RENEWABLES_SECONDS", "60"))),
        ("load", int(os.getenv("REFRESH_LOAD_SECONDS", "60"))),  # after renewables: uses them
        # Day-ahead prices for the balancing panel: a cache hit (6 h once complete)
        # costs nothing, so checking every minute only calls ENTSO-E while missing.
        ("day_ahead", int(os.getenv("REFRESH_DAY_AHEAD_SECONDS", "60"))),
        # Every 2 min: 22 physical flows each run, the 22 total schedules every
        # other run, day-ahead schedules hourly (on average 33 calls per run).
        ("borders", int(os.getenv("REFRESH_BORDERS_SECONDS", "120"))),
        ("outages", int(os.getenv("REFRESH_OUTAGES_SECONDS", "600"))),  # 8 calls; unplanned outages matter
        # Live box: minute NRV (one netztransparenz call), new values arrive every minute.
        ("nrv_live", 1),   # decides itself what is due (refresh_nrv_live)
    )
    LANES: dict[str, tuple[str, ...]] = {"balancing": ("balancing",), "fast": ("renewables", "load"),
                                         "slow": ("day_ahead", "borders", "outages"), "live": ("nrv_live",)}
    # Jobs that rebuild another job's panel.
    PANEL_OF: dict[str, str] = {}
    TICK_SECONDS = 5
    LANE_TICK = {"live": 1.0}
    PANEL_WAIT = 8           # normal answers are there by then
    LATE_WAIT = 20           # rebuild with the late answers so far, even if others are still missing
    RETRY_AFTER = (10, 20, 40)
    RETRY_MAX_PARTS = 12     # more failures than that: ENTSO-E is down, wait for the regular slot

    def __init__(self) -> None:
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._last_attempt: dict[str, float] = {}
        self._retry: dict[str, tuple[int, float, float]] = {}   # job -> (tries so far, due at, start of the regular run)
        self._warmed: dict[str, tuple[Date, bool]] = {}         # job -> next day already built, and whether in the last minutes
        self.last_ok: dict[str, str] = {}
        self.last_error: dict[str, str] = {}

    @property
    def running(self) -> bool:
        return any(t.is_alive() for t in self._threads)

    def jobs(self) -> dict[str, Any]:
        return {
            "balancing": refresh_balancing,
            "renewables": lambda: fetch_renewables(None, True),
            "load": lambda: fetch_load(None, True),
            "borders": lambda: fetch_borders(None, DEFAULT_NEIGHBORS, True),
            "outages": lambda: fetch_outages(None, True),
            "day_ahead": refresh_day_ahead,
            "nrv_live": refresh_nrv_live,
        }

    @classmethod
    def key_of(cls, name: str, d: Date) -> str:
        panel = cls.PANEL_OF.get(name, name)
        return cache_key(panel, d, DEFAULT_NEIGHBORS if panel == "borders" else None)

    @classmethod
    def keys_for(cls, d: Date) -> set[str]:
        return {cls.key_of(name, d) for name, _ in cls.SCHEDULE}

    QUALITY_RANK = {"complete": 2, "partial": 1, "unavailable": 0}

    def _keep_better_previous(self, name: str, key: str, before: Any, before_stored: float | None) -> None:
        """A transient upstream failure must not replace a complete panel with a
        partial/empty one. The previous value is put back with its ORIGINAL
        build time, so tiles keep showing its true age, and it is only kept
        while younger than STALE_MAX_SECONDS; after that the new state wins."""
        after = CACHE.get_stale(key, STALE_MAX_SECONDS)
        if before is None or after is None or after is before:
            return
        if before.get("kept"):   # already lived on older answers: not twice
            return
        panel = self.PANEL_OF.get(name, name)
        old_q = panel_quality(panel, before)["state"]
        new_q = panel_quality(panel, after)["state"]
        if self.QUALITY_RANK[new_q] < self.QUALITY_RANK[old_q]:
            CACHE.set(key, before, 60, stored=before_stored)
            self.last_error[name] = f"kept previous {old_q} result; new result was {new_q}"
            LOG.warning("refresh %s: new result %s, keeping previous %s result", name, new_q, old_q)

    def _plan_retry(self, name: str, now: float, cycle: float, tries: int) -> None:
        start = window_start(datetime.now(BERLIN).date())
        if PARTS.pending(name, start):   # not a try: only picks up what is on its way
            self._retry[name] = (tries - 1, now, cycle)
            return
        failing = PARTS.failing(name, start)
        if failing and len(failing) <= self.RETRY_MAX_PARTS and tries < len(self.RETRY_AFTER):
            self._retry[name] = (tries, now + self.RETRY_AFTER[tries], cycle)
            LOG.info("refresh %s: no answer for %s, asking again in %d s", name, ", ".join(failing), self.RETRY_AFTER[tries])

    def _warm_up(self, name: str) -> None:
        tomorrow = datetime.now(BERLIN).date() + timedelta(days=1)
        build = {"renewables": lambda: fetch_renewables(tomorrow.isoformat(), True), "load": lambda: fetch_load(tomorrow.isoformat(), True),
                 "borders": lambda: fetch_borders(tomorrow.isoformat(), DEFAULT_NEIGHBORS, True),
                 "outages": lambda: fetch_outages(tomorrow.isoformat(), True)}.get(name)
        stage = (tomorrow, day_bounds(tomorrow.isoformat())[0] - datetime.now(UTC) <= timedelta(minutes=4))
        if build is None or self._warmed.get(name) == stage or not is_live(tomorrow):
            return
        self._warmed[name] = stage
        try:
            build()
        except Exception as e:   # then the regular run after midnight builds it
            log_upstream(f"warm-up {name}", e)

    def manages(self, key: str) -> bool:
        return self.running and key in self.keys_for(datetime.now(BERLIN).date())

    def run_once(self, now: float | None = None, lane: str | None = None) -> list[str]:
        """Run every job (of one lane, or all) whose interval has elapsed; returns the names run."""
        now = time.monotonic() if now is None else now
        jobs, ran = self.jobs(), []
        for name, every in self.SCHEDULE:
            if lane is not None and name not in self.LANES[lane]:
                continue
            if self._stop.is_set():
                break
            last, retry = self._last_attempt.get(name), self._retry.get(name)
            regular = last is None or now - last >= every
            if not regular and (retry is None or now < retry[1]):
                continue
            if not regular and now < retry[1] + self.LATE_WAIT and PARTS.pending(name, window_start(datetime.now(BERLIN).date())):
                continue
            self._retry.pop(name, None)
            if regular:
                self._last_attempt[name] = now
                cycle, tries = time.time(), 0
            else:   # answers of this cycle are reused, only the failed ones are asked again
                cycle, tries = retry[2], retry[0] + 1
                PARTS.reuse_since[name] = cycle
            started = time.monotonic()
            PARTS.deadline[name] = started + self.PANEL_WAIT
            key = self.key_of(name, datetime.now(BERLIN).date())
            before, before_stored = CACHE.get_stale(key, STALE_MAX_SECONDS), CACHE.stored_at(key)
            try:
                jobs[name]()
                self.last_ok[name] = datetime.now(BERLIN).isoformat(timespec="seconds")
                self.last_error.pop(name, None)
                self._keep_better_previous(name, key, before, before_stored)
                LOG.debug("refresh %s done in %.1fs", name, time.monotonic() - started)
            except Exception as e:  # never let one panel stop the loop
                self.last_error[name] = f"{type(e).__name__}: {mask_secret(str(e))[:200]}"
                log_upstream(f"refresh {name}", e)
            finally:
                PARTS.reuse_since.pop(name, None)
                PARTS.deadline.pop(name, None)
            self._plan_retry(name, now + time.monotonic() - started, cycle, tries)
            self._warm_up(name)
            ran.append(name)
        return ran

    def _loop(self, lane: str) -> None:
        LOG.info("background refresher lane %s started: %s", lane, {n: e for n, e in self.SCHEDULE if n in self.LANES[lane]})
        while not self._stop.is_set():
            self.run_once(lane=lane)
            self._stop.wait(min(self.TICK_SECONDS, self.LANE_TICK.get(lane, self.TICK_SECONDS)))

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._threads = [threading.Thread(target=self._loop, args=(lane,), name=f"refresher-{lane}", daemon=True)
                         for lane in self.LANES]
        for t in self._threads:
            t.start()

    def stop(self) -> None:
        self._stop.set()
        PARTS.close()
        for t in self._threads:
            t.join(timeout=10)
        self._threads = []


REFRESHER = BackgroundRefresher()


@asynccontextmanager
async def lifespan(_app):
    if BACKGROUND_REFRESH and API_KEY:
        REFRESHER.start()
    else:
        LOG.info("background refresher disabled (BACKGROUND_REFRESH=%s, API key %s)",
                 BACKGROUND_REFRESH, "set" if API_KEY else "missing")
    try:
        yield
    finally:
        REFRESHER.stop()


app = FastAPI(
    title="ENTSO-E Desk",
    version=VERSION,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)
# JSON panels (~20-240 KB) and the bundled Plotly (~4.6 MB) compress 5-10x;
# free-tier outbound bandwidth and first paint on mobile both benefit.
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)


@app.middleware("http")
async def optional_basic_auth(request, call_next):
    """Optional Basic Auth plus conservative browser security headers."""
    if AUTH_ENABLED and request.url.path != "/health":
        auth = request.headers.get("Authorization", "")
        valid = False
        if auth.startswith("Basic "):
            try:
                raw = base64.b64decode(auth[6:], validate=True).decode("utf-8")
                username, password = raw.split(":", 1)
                valid = hmac.compare_digest(username, DASHBOARD_USERNAME) and hmac.compare_digest(
                    password, DASHBOARD_PASSWORD
                )
            except (ValueError, UnicodeDecodeError):
                valid = False
        if not valid:
            response = PlainTextResponse(
                "Authentication required",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="ENTSO-E Desk"'},
            )
        else:
            response = await call_next(request)
    else:
        response = await call_next(request)

    # Static assets are versioned via ?v=... in index.html: browsers may keep
    # them for a day instead of re-downloading/re-gzipping Plotly each visit.
    if request.url.path.startswith("/static/") and request.url.query.startswith("v="):
        response.headers.setdefault("Cache-Control", "public, max-age=86400, immutable")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; worker-src 'self' blob:; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'none'",
    )
    return response


app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    # Browsers and crawlers request /favicon.ico regardless of <link rel=icon>.
    return FileResponse(BASE_DIR / "static" / "favicon.ico", media_type="image/x-icon",
                        headers={"Cache-Control": "public, max-age=86400"})


@app.get("/", response_class=HTMLResponse)
def index():
    html = (BASE_DIR / "templates" / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace("__REFRESH_SECONDS__", str(REFRESH_SECONDS)))


@app.get("/health")
def health():
    return {"ok": True, "version": VERSION, "configured": bool(API_KEY), "auth_enabled": AUTH_ENABLED, "public_ok": PUBLIC_OK,
            "netztransparenz": ntp.configured(), "time": datetime.now(BERLIN).isoformat(),
            "background_refresh": REFRESHER.running, "refreshed": REFRESHER.last_ok,
            "refresh_errors": REFRESHER.last_error,
            "refresh_lanes": {lane: {n: e for n, e in REFRESHER.SCHEDULE if n in jobs} for lane, jobs in REFRESHER.LANES.items()}}


@app.get("/api/nrv-live")
async def api_nrv_live(after: str | None = None):
    """Live box: minute NRV of the hour up to now and the NRV traffic light.
    With ?after=<mark the page has>, waits up to 25 s for newer data (long
    poll) and answers 204 if none came, so a new minute reaches the page within
    about a second of the server having it."""
    if not REFRESHER.running:
        hit = CACHE.get(NRV_LIVE_KEY)
        if hit is None:
            built = await run_in_threadpool(build_nrv_live)
            hit = CACHE.set(NRV_LIVE_KEY, {**built, "mark": live_mark(built)}, 20)
        return Response(status_code=204) if after is not None and hit.get("mark") == after else hit
    deadline = time.monotonic() + LIVE_WAIT_SECONDS
    while True:
        hit = CACHE.get_stale(NRV_LIVE_KEY, 300)
        if hit is not None and (after is None or hit.get("mark") != after):
            return hit
        if time.monotonic() >= deadline:
            return Response(status_code=204)
        await asyncio.sleep(0.5)


@app.get("/api/freshness")
def api_freshness():
    """Cheap poll target for the browser: when was each of today's panels built?

    Reads the cache only (never upstream). The page re-downloads a panel only
    when its timestamp changed, instead of pulling all five every few minutes.
    """
    d = datetime.now(BERLIN).date()
    panels = {}
    for name in ("renewables", "load", "borders", "outages", "balancing"):
        key = cache_key(name, d, DEFAULT_NEIGHBORS if name == "borders" else None)
        value = CACHE.get_stale(key, STALE_MAX_SECONDS)
        panels[name] = value.get("updated") if isinstance(value, dict) else None
    live = CACHE.get_stale(NRV_LIVE_KEY, 300)
    return {"date": d.isoformat(), "background": REFRESHER.running, "panels": panels,
            "checked": {n: REFRESHER.last_ok.get(n) for n in panels},   # last run, also when nothing had changed
            "mark": f"{zlib.crc32(json.dumps([d.isoformat(), panels]).encode()):08x}",
            "live": live.get("updated") if isinstance(live, dict) else None}


@app.get("/api/watch")
async def api_watch(after: str | None = None):
    """/api/freshness as a long poll: answers as soon as a panel has new content
    (its mark differs from ?after), at the latest after 25 s."""
    deadline = time.monotonic() + LIVE_WAIT_SECONDS
    while True:
        state = api_freshness()
        if after is None or state["mark"] != after or not state["background"] or time.monotonic() >= deadline:
            return state
        await asyncio.sleep(0.5)


# Official "through" timestamp per panel whose age decides "stale" (v5.9).
OFFICIAL_THROUGH = {"renewables": "actual_through", "load": "residual_through", "borders": "physical_through"}


def staleness(name: str, data: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Age of the newest OFFICIAL MTU on the live day, computed per response
    (the cached panel cannot know how old it is when it is served).

    panel_quality() only says whether the series exist. A panel can be
    "complete" and five hours old (10.11.2026: Amprion silent since 09:45,
    status bar green); this is the missing half."""
    key = OFFICIAL_THROUGH.get(name)
    now = now or datetime.now(BERLIN)
    if not key or data.get("date") != now.date().isoformat():
        return {}
    through = (data.get("freshness") or {}).get(key)
    start = day_bounds(data["date"])[0]
    newest_end = parse_dt(through) + QH if through else start
    age = max(0, int((now - newest_end).total_seconds() // 60))
    return {"official_age_min": age, "stale": age > STALE_ACTUAL_MINUTES, "stale_after_min": STALE_ACTUAL_MINUTES}


def panel_response(name, fn):
    data = fn()
    out = {**data, "quality": panel_quality(name, data)}
    if "freshness" in data:
        out["freshness"] = {**data["freshness"], **staleness(name, data)}
    return out


MIN_DAY = Date(2015, 1, 5)


def check_day(day: Date | None) -> None:
    # Arbitrary dates are cache misses that each cost ~150 upstream calls.
    if day is None:
        return
    today = datetime.now(BERLIN).date()
    if not (MIN_DAY <= day <= today + timedelta(days=2)):
        raise HTTPException(status_code=422, detail=f"day must be between {MIN_DAY} and {today + timedelta(days=2)}")


def endpoint_guard(fn):
    try:
        return fn()
    except LookupError as e:
        raise HTTPException(status_code=404, detail=f"ENTSO-E: {e}")
    except Exception as e:
        # No traceback: chained upstream exceptions may carry request URLs.
        log_upstream("panel failed", e, logging.ERROR)
        raise HTTPException(status_code=502, detail=mask_secret(str(e)))


@app.get("/api/renewables")
def api_renewables(day: Date | None = None):
    check_day(day)
    return endpoint_guard(lambda: panel_response("renewables", lambda: fetch_renewables(day.isoformat() if day else None, False)))


@app.get("/api/load")
def api_load(day: Date | None = None):
    check_day(day)
    return endpoint_guard(lambda: panel_response("load", lambda: fetch_load(day.isoformat() if day else None, False)))


@app.get("/api/borders")
def api_borders(day: Date | None = None, neighbors: str = Query(default=",".join(DEFAULT_NEIGHBORS))):
    check_day(day)
    selected = [x.strip().upper() for x in neighbors.split(",") if x.strip()]
    return endpoint_guard(lambda: panel_response("borders", lambda: fetch_borders(day.isoformat() if day else None, selected, False)))


@app.get("/api/outages")
def api_outages(day: Date | None = None):
    check_day(day)
    return endpoint_guard(lambda: panel_response("outages", lambda: fetch_outages(day.isoformat() if day else None, False)))


@app.get("/api/balancing")
def api_balancing(day: Date | None = None):
    check_day(day)
    return endpoint_guard(lambda: panel_response("balancing", lambda: fetch_balancing(day.isoformat() if day else None, False)))




if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")), reload=False)
