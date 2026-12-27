from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo


def get_zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def resolve(day: date, wall: time, zone: ZoneInfo) -> datetime:
    """The aware datetime in `zone` for local date `day` at wall-clock time `wall`.

    Skipped wall times are shifted forward by the gap; repeated ones resolve to
    the first occurrence (fold=0).
    """
    naive = datetime.combine(day, wall)
    first = naive.replace(tzinfo=zone, fold=0)
    # Round-trip through UTC so the result carries a valid local time and offset.
    return first.astimezone(timezone.utc).astimezone(zone)
