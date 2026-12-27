from datetime import date, datetime, time
from zoneinfo import ZoneInfo


def get_zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def resolve(day: date, wall: time, zone: ZoneInfo) -> datetime:
    """The aware datetime in `zone` for local date `day` at wall-clock time `wall`."""
    return datetime.combine(day, wall, tzinfo=zone)
