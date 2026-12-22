"""How the newest wind and solar forecast stood a while ago.

ENTSO-E only hands out the newest version of the running forecast (A18), so the
desk remembers the versions of the last hour itself. In memory: after a restart
the comparison is back within 75 minutes.
"""
from __future__ import annotations

from datetime import datetime, timedelta

Forecast = dict[datetime, float]   # quarter hour -> MW


class ForecastHistory:
    KEEP = timedelta(minutes=75)

    def __init__(self) -> None:
        self.versions: list[tuple[datetime, Forecast]] = []   # (first seen, forecast), oldest first

    def add(self, seen: datetime, forecast: Forecast) -> None:
        if not forecast or (self.versions and self.versions[-1][1] == forecast):
            return
        self.versions.append((seen, dict(forecast)))
        while len(self.versions) > 1 and self.versions[1][0] <= seen - self.KEEP:   # keep the one that was valid then
            self.versions.pop(0)

    def at(self, t: datetime) -> Forecast | None:
        """The forecast as it stood at t; None if the desk was not watching yet."""
        known = [f for seen, f in self.versions if seen <= t]
        return known[-1] if known else None
