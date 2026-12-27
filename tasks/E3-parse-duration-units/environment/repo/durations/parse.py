"""Parse duration strings such as "1h30m" or "90s" into seconds."""
import re

_DURATION = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?")


def parse_duration(text: str) -> int:
    """Return the number of seconds described by `text`.

    Units are h, m and s, written in that order, lowercase only.
    Raises ValueError for anything else.
    """
    m = _DURATION.fullmatch(text)
    if not text or m is None:
        raise ValueError(f"invalid duration: {text!r}")
    hours, minutes, seconds = (int(g) if g else 0 for g in m.groups())
    return hours * 3600 + minutes * 60 + seconds
