from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from .localtime import get_zone, resolve


@dataclass(frozen=True)
class DailyRule:
    at: time
    tz: str

    def next_run(self, after: datetime) -> datetime:
        """Earliest run strictly after `after` (an aware datetime), in this rule's zone."""
        if after.tzinfo is None:
            raise ValueError("after must be timezone-aware")
        zone = get_zone(self.tz)
        after_local = after.astimezone(zone)
        day = after_local.date()
        while True:
            candidate = resolve(day, self.at, zone)
            if candidate.astimezone(timezone.utc) > after.astimezone(timezone.utc):
                return candidate
            day += timedelta(days=1)


def parse_rule(text: str) -> DailyRule:
    """Parse 'daily HH:MM Zone/Name'."""
    kind, hhmm, tz = text.split()
    if kind != "daily":
        raise ValueError(f"unsupported rule kind: {kind}")
    hour, minute = (int(p) for p in hhmm.split(":"))
    get_zone(tz)
    return DailyRule(time(hour, minute), tz)
