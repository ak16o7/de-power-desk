"""One unanswered ENTSO-E request must not hold up a panel (v5.11).

Measured 21.12.2026: a single gateway timeout discarded the whole border panel
(rebuilt every 4-10 min instead of 2) and blanked the latest forecast for a
minute. Now the part keeps its last answer, only that part is asked again, and
the page is told how old it is. A rebuild with the same content keeps its stamp.
"""
import asyncio
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from app import main as m

BERLIN, UTC = m.BERLIN, m.UTC


def doc(start, end, value=100, psrs=("B16", "B18", "B19")):
    n = int((end - start).total_seconds() // 900)
    points = "".join(f"<Point><position>{i + 1}</position><quantity>{value}</quantity></Point>" for i in range(n))
    ts = "".join(f"<TimeSeries><MktPSRType><psrType>{p}</psrType></MktPSRType><curveType>A01</curveType><Period><timeInterval>"
                 f"<start>{start:%Y-%m-%dT%H:%MZ}</start><end>{end:%Y-%m-%dT%H:%MZ}</end></timeInterval><resolution>PT15M</resolution>{points}</Period></TimeSeries>"
                 for p in psrs)
    return f'<GL_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-6:generationloaddocument:3:0">{ts}</GL_MarketDocument>'.encode()


class Upstream:
    """entsoe_request with parts that can be switched off."""
    def __init__(self):
        self.down, self.empty, self.slow, self.calls, self.value = set(), set(), {}, [], 100
        self.lock = threading.Lock()

    def __call__(self, params, start, end):
        name = m.part_name(params)[1]
        with self.lock:
            self.calls.append(name)
        if name in self.slow:
            self.slow[name].wait(5)
        if name in self.down:
            raise RuntimeError("ENTSO-E API: uu-gateway-router/connectTimeout")
        if name in self.empty:
            raise LookupError("No matching data found")
        return doc(start, end, 200 if name == "A69/A18" else self.value)


class Base(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()
        self.up = Upstream()
        self.clock = [datetime.now(BERLIN).replace(hour=12, minute=0, second=0, microsecond=0).timestamp()]
        for p in (patch.object(m, "entsoe_request", side_effect=self.up), patch.object(m, "GAPFILL", False),
                  patch.object(m.time, "time", side_effect=lambda: self.clock[0])):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(m.CACHE.clear)
        self.start, self.end = m.window_start(datetime.now(BERLIN).date()), m.day_bounds(None)[1]

    def later(self, seconds):
        self.clock[0] += seconds


class KeptPartTests(Base):
    def current(self, panel):
        return {p["v"] for p in panel["series"]["Solar Current"]}

    def test_latest_forecast_survives_a_failed_request(self):
        self.assertEqual(self.current(m.fetch_renewables(None, True)), {200})
        self.up.down.add("A69/A18")
        self.later(60)
        panel = m.fetch_renewables(None, True)
        self.assertEqual(self.current(panel), {200})              # not blank, not the intraday forecast
        self.assertEqual({p["v"] for p in panel["series"]["Solar Forecast"]}, {200})
        self.assertEqual(panel["kept"], [])                       # one missed minute is not worth a warning
        self.later(180)
        kept = m.fetch_renewables(None, True)["kept"]
        self.assertEqual([k["part"] for k in kept], ["A69/A18"])
        self.assertEqual(datetime.fromisoformat(kept[0]["since"]).timestamp(), self.clock[0] - 240)
        self.up.down.clear()
        self.assertEqual(m.fetch_renewables(None, True)["kept"], [])

    def test_missing_from_the_start_is_said_at_once(self):
        self.up.down.add("A69/A18")
        panel = m.fetch_renewables(None, True)
        self.assertEqual(panel["kept"], [{"part": "A69/A18", "why": "error", "since": None}])

    def test_not_published_yet_is_no_failure(self):
        self.up.empty.add("A69/A18")                              # before about 10:20 there is none
        self.assertEqual(m.fetch_renewables(None, True)["kept"], [])
        self.assertEqual(m.PARTS.failing("renewables", self.start), [])

    def test_no_data_after_data_keeps_the_values(self):
        m.fetch_renewables(None, True)
        self.up.empty.add("A69/A18")
        self.later(300)
        panel = m.fetch_renewables(None, True)
        self.assertEqual(self.current(panel), {200})
        self.assertEqual(panel["kept"][0]["why"], "no_data")

    def test_too_old_counts_as_missing(self):
        m.fetch_renewables(None, True)
        self.up.down.add("A69/A18")
        self.later(m.FORECAST_KEEP_SECONDS + 1)
        panel = m.fetch_renewables(None, True)
        self.assertEqual(panel["series"].get("Solar Current") or [], [])
        self.assertIsNone(panel["kept"][0]["since"])

    def test_one_silent_border_does_not_stop_the_others(self):
        m.fetch_borders(None, ["FR", "AT"], True)
        self.up.down.add("A11|AT>DE_LU")
        self.up.value = 300
        self.later(360)
        panel = m.fetch_borders(None, ["FR", "AT"], True)
        self.assertEqual(panel["quality"]["state"] if "quality" in panel else m.panel_quality("borders", panel)["state"], "complete")
        self.assertEqual([k["part"] for k in panel["kept"]], ["A11|AT>DE_LU"])
        # FR 300 - 300, AT kept import 100 - new export 300
        self.assertEqual({p["v"] for p in panel["series"]["Net Physical Import"]}, {-200})

    def test_outage_zone_keeps_its_last_complete_answer(self):
        rows, state = [{"x": 1}], ["ok"]
        with patch.object(m, "_fetch_outage_pages", side_effect=lambda *a: (list(rows) if state[0] == "ok" else [], state[0], 1)):
            def get():
                return m.PARTS.get("outages", "A80|FR", self.start, self.end, lambda: m._fetch_outage_pages("FR", "A80", None, None),
                                   ok=lambda r: r[1] in m.OK_STATES)
            get()
            state[0] = "error"
            self.assertEqual(get(), (rows, "ok", 1))
        self.assertEqual(m.PARTS.failing("outages", self.start), ["A80|FR"])

    def test_documents_that_cannot_change_are_never_marked(self):
        m.fetch_renewables(None, True)
        self.up.down.add("A69/A01")
        self.later(m.FIXED_DOC_SECONDS + 60)
        panel = m.fetch_renewables(None, True)
        self.assertTrue(panel["series"]["RES Day-ahead"])
        self.assertEqual(panel["kept"], [])

    def test_other_days_are_not_kept(self):
        m.fetch_renewables("2026-12-01", True)
        self.up.down.add("A69/A18")
        panel = m.fetch_renewables("2026-12-01", True)
        self.assertEqual((panel["series"].get("Solar Current") or [], panel["kept"]), ([], []))


class RefresherTests(Base):
    def refresher(self, *jobs):
        r = m.BackgroundRefresher()
        every = dict(m.BackgroundRefresher.SCHEDULE)
        r.SCHEDULE = tuple((j, every[j]) for j in jobs)
        return r

    def test_only_the_failed_part_is_asked_again(self):
        r = self.refresher("borders")
        with patch.object(m, "DEFAULT_NEIGHBORS", ["FR", "AT"]):
            self.up.down.add("A11|AT>DE_LU")
            with self.assertLogs("de_power_desk"):
                self.assertEqual(r.run_once(now=1000.0), ["borders"])
            self.up.calls.clear()
            self.up.down.clear()
            self.assertEqual(r.run_once(now=1005.0), [])
            self.later(12)
            self.assertEqual(r.run_once(now=1012.0), ["borders"])
            self.assertEqual(self.up.calls, ["A11|AT>DE_LU"])
            self.assertEqual(r.run_once(now=1030.0), [])           # answered: no further retry
            self.assertEqual(r.run_once(now=1120.0), ["borders"])  # regular rhythm unchanged

    def test_a_slow_answer_does_not_hold_up_the_panel(self):
        r = self.refresher("borders")
        r.PANEL_WAIT = 0.3
        slow = "A11|AT>DE_LU"
        net = lambda: {p["v"] for p in self.panel("borders")["series"]["Net Physical Import"]}
        with patch.object(m, "DEFAULT_NEIGHBORS", ["FR", "AT"]):
            r.run_once(now=1000.0)
            self.assertEqual(net(), {0})
            self.up.value, self.up.slow[slow] = 300, threading.Event()
            self.later(120)
            t = time.perf_counter()
            r.run_once(now=1120.0)
            self.assertLess(time.perf_counter() - t, 2)
            self.assertEqual(net(), {-200})                         # built without it: AT import still 100
            self.assertEqual(self.panel("borders")["kept"], [])     # on its way, not failed
            self.assertEqual(r.run_once(now=1125.0), [])            # nothing new yet
            self.up.calls.clear()
            self.up.slow[slow].set()
            while m.PARTS.pending("borders", self.start):
                time.sleep(0.01)
            self.later(10)
            self.assertEqual(r.run_once(now=1130.0), ["borders"])
            self.assertEqual((net(), self.up.calls), ({0}, []))     # the late answer is in, nothing asked twice
            self.assertEqual(r.run_once(now=1150.0), [])
        m.PARTS.close()

    def test_retries_stop_after_three(self):
        r = self.refresher("renewables")
        self.up.down.add("A69/A18")
        ran = []
        with self.assertLogs("de_power_desk"):
            for t in range(0, 60, 5):
                ran += [t] if r.run_once(now=1000.0 + t) else []
                self.later(5)
        self.assertEqual(ran, [0, 15, 40])     # +10 and +20 s, next tick; then the regular slot

    def test_no_quick_retry_when_entsoe_is_down(self):
        r = self.refresher("borders")
        self.up.down.update(f"A11|{a}>{b}" for n in m.DEFAULT_NEIGHBORS for a, b in ((n, "DE_LU"), ("DE_LU", n)))
        with self.assertLogs("de_power_desk"):
            r.run_once(now=1000.0)
        self.assertEqual(r.run_once(now=1015.0), [])

    def panel(self, name="renewables"):
        return m.CACHE.get_stale(r_key(name), 3600)

    def test_same_content_keeps_its_stamp(self):
        r = self.refresher("renewables")
        r.run_once(now=1000.0)
        first = self.panel()["updated"]
        self.later(60)
        r.run_once(now=1060.0)
        self.assertEqual(self.panel()["updated"], first)
        self.up.value = 150
        self.later(60)
        r.run_once(now=1120.0)
        self.assertNotEqual(self.panel()["updated"], first)

    def test_the_page_never_sees_a_stamp_that_is_taken_back(self):
        r, stored = self.refresher("renewables"), []
        r.run_once(now=1000.0)
        self.later(60)
        with patch.object(m.CACHE, "set", side_effect=lambda key, value, *a, **k: (stored.append(value["updated"]) if key == r_key("renewables") else None, value)[1]):
            r.run_once(now=1060.0)
        self.assertEqual(stored, [self.panel()["updated"]])

    def test_turning_stale_counts_as_a_change(self):
        d = datetime.now(BERLIN).date()
        through = m.day_bounds(None)[0]
        key = r_key("renewables")
        limit = timedelta(minutes=m.STALE_ACTUAL_MINUTES)
        panel = {"date": d.isoformat(), "series": {}, "freshness": {"actual_through": through.isoformat()}}
        built = through + limit
        before = {**panel, "updated": built.astimezone(BERLIN).isoformat()}
        m.CACHE.set(key, before, 60)
        for age, same in ((limit + timedelta(minutes=5), True), (limit + timedelta(minutes=30), False)):
            now = (through + age).astimezone(BERLIN)
            with patch.object(m, "datetime", wraps=datetime) as clock:
                clock.now.side_effect = lambda tz=None: now
                value = m.keep_stamp_if_unchanged(key, {**panel, "updated": now.isoformat()})
            self.assertEqual(value["updated"] == before["updated"], same)

    def test_outage_clock_times_are_no_content(self):
        a = {"updated": "x", "kpi": {"as_of": "1", "compare_to": "2", "de": 5}, "series": {}}
        b = {"updated": "y", "kpi": {"as_of": "3", "compare_to": "4", "de": 5}, "series": {}}
        now = datetime.now(BERLIN)
        self.assertEqual(m.panel_content("outages", a, now), m.panel_content("outages", b, now))


def r_key(name):
    return m.BackgroundRefresher.key_of(name, datetime.now(BERLIN).date())


class OtherDaysTests(unittest.TestCase):
    """Someone clicking through past days must not take today's requests away."""
    def test_limiter_leaves_a_reserve(self):
        limiter = m.SlidingWindowLimiter(3)
        limiter.acquire(0, reserve=1), limiter.acquire(0, reserve=1)
        with self.assertRaises(RuntimeError):
            limiter.acquire(0, reserve=1)
        limiter.acquire(0)                                 # today still gets one
        with self.assertRaises(RuntimeError):
            limiter.acquire(0)

    def test_only_other_days_leave_it(self):
        seen = []
        today, past = m.day_bounds(None), m.day_bounds("2026-12-01")
        with patch.object(m, "API_KEY", "k"), patch.object(m.UPSTREAM_LIMITER, "acquire", side_effect=lambda **k: seen.append(k)), \
                patch.object(m.SESSION, "get", side_effect=m.requests.ConnectionError):
            for start, end, _ in (today, past, (today[0] - timedelta(days=1), today[1], None)):   # the last one: outages
                with self.assertRaises(RuntimeError):
                    m.entsoe_request({"documentType": "A75"}, start, end)
        self.assertEqual([k.get("reserve", 0) > 0 for k in seen], [False, True, False])


class WatchTests(unittest.TestCase):
    def setUp(self):
        m.CACHE.clear()
        self.addCleanup(m.CACHE.clear)

    def test_answers_as_soon_as_a_panel_changes(self):
        async def scenario():
            mark = (await m.api_watch())["mark"]
            waiting = asyncio.create_task(m.api_watch(mark))
            await asyncio.sleep(0.05)
            self.assertFalse(waiting.done())
            m.CACHE.set(r_key("load"), {"updated": "2026-12-21T12:00:00+01:00"}, 60)
            state = await asyncio.wait_for(waiting, 2)
            self.assertEqual(state["panels"]["load"], "2026-12-21T12:00:00+01:00")
            self.assertNotEqual(state["mark"], mark)
        with patch.object(m.BackgroundRefresher, "running", True):
            asyncio.run(scenario())

    def test_gives_up_waiting_and_tells_the_last_check(self):
        async def scenario():
            mark = (await m.api_watch())["mark"]
            return mark, await asyncio.wait_for(m.api_watch(mark), 2)
        with patch.object(m.BackgroundRefresher, "running", True), patch.object(m, "LIVE_WAIT_SECONDS", 0), \
                patch.dict(m.REFRESHER.last_ok, {"load": "2026-12-21T12:01:00+01:00"}):
            mark, state = asyncio.run(scenario())
        self.assertEqual((state["mark"], state["checked"]["load"]), (mark, "2026-12-21T12:01:00+01:00"))

    def test_page_uses_it(self):
        js = Path("app/static/app.js").read_text(encoding="utf-8")
        for needle in ("/api/watch", "keptAt: ['{p} Stand {t}', '{p} as of {t}']", "document.visibilityState === 'visible'", "checkedAt('outages'"):
            self.assertIn(needle, js)


if __name__ == "__main__":
    unittest.main()
