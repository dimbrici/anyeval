import re

_SMALL = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to"}


def truncate_words(text: str, limit: int, suffix: str = "...") -> str:
    """Cut `text` at a word boundary so the result (with suffix) is at most `limit` chars."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    room = max(limit - len(suffix), 0)
    cut = text[:room]
    if room < len(text) and not text[room].isspace() and " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip() + suffix


def title_case(text: str) -> str:
    words = re.split(r"(\s+)", text.strip())
    out = []
    first = True
    for w in words:
        if not w or w.isspace():
            out.append(w)
            continue
        low = w.lower()
        out.append(low if (low in _SMALL and not first) else low[:1].upper() + low[1:])
        first = False
    return "".join(out)
