"""Parse duration strings such as "1h30m" or "90S" into seconds."""
import re

_WHOLE = re.compile(r"(?:\d+[hms])+", re.IGNORECASE)
_PART = re.compile(r"(\d+)([hms])", re.IGNORECASE)
_UNIT_SECONDS = {"h": 3600, "m": 60, "s": 1}


def parse_duration(text: str) -> int:
    """Return the number of seconds described by `text`.

    Accepts h, m, s units in any case and any order; each unit at most once.
    Raises ValueError for anything else.
    """
    if not isinstance(text, str) or not _WHOLE.fullmatch(text):
        raise ValueError(f"invalid duration: {text!r}")
    total = 0
    seen = set()
    for number, unit in _PART.findall(text):
        unit = unit.lower()
        if unit in seen:
            raise ValueError(f"repeated unit in duration: {text!r}")
        seen.add(unit)
        total += int(number) * _UNIT_SECONDS[unit]
    return total
