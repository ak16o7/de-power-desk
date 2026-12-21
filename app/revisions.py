"""How the TSO forecast for the next quarter hours has changed.

ENTSO-E only hands out the newest version of the running forecast (A18), so the
desk remembers the versions of the last hour itself. In memory: after a restart
the last comparison is back within 75 minutes.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

Forecast = dict[str, dict[datetime, float]]   # technology -> quarter hour -> MW
QH = timedelta(minutes=15)


def quarter_hour(t: datetime) -> datetime:
    """Start of the quarter hour that contains t."""
    return t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0)


class ForecastHistory:
    LAGS = (15, 30, 60)   # minutes before the current quarter hour

    def __init__(self) -> None:
        self.day: date | None = None
        self.versions: list[tuple[datetime, Forecast]] = []   # (first seen, forecast), oldest first

    def add(self, day: date, seen: datetime, forecast: Forecast) -> None:
        if day != self.day:
            self.day, self.versions = day, []
        if not any(forecast.values()) or (self.versions and self.versions[-1][1] == forecast):
            return
        self.versions.append((seen, forecast))
        limit = seen - timedelta(minutes=max(self.LAGS)) - QH
        while len(self.versions) > 1 and self.versions[1][0] <= limit:   # keep the one that was valid at the limit
            self.versions.pop(0)

    def before(self, at: datetime, minutes: int) -> Forecast | None:
        """The forecast as it stood `minutes` before `at`; None if the desk was not watching yet."""
        known = [f for seen, f in self.versions if seen <= at - timedelta(minutes=minutes)]
        return known[-1] if known else None

    def table(self, at: datetime, times: list[datetime], latest: Forecast, day_ahead: Forecast) -> dict:
        """MW change per technology and quarter hour against day-ahead and against the
        forecast as it stood at the start of an earlier quarter hour: at 12:32 those
        are 12:15, 12:00 and 11:30."""
        at = quarter_hour(at)
        since = self.versions[0][0] if self.versions else None
        old = {str(m): self.before(at, m) for m in self.LAGS} | {"da": day_ahead}

        def row(tech: str, ref: Forecast | None) -> list[float | None]:
            now, then = latest.get(tech, {}), (ref or {}).get(tech, {})
            return [round(now[t] - then[t], 1) if t in now and t in then else None for t in times]
        return {"times": [t.isoformat() for t in times],
                "as_of": at.isoformat(),
                "since": (quarter_hour(since - timedelta(microseconds=1)) + QH).isoformat() if since else None,   # first quarter hour known
                "values": {tech: {name: row(tech, ref) for name, ref in old.items()} for tech in latest}}
