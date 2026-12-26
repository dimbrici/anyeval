import re
import unicodedata


def slugify(text: str, max_len: int = 60, sep: str = "-", empty: str = "untitled") -> str:
    """Turn arbitrary text into a lowercase, ASCII slug joined by `sep`."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    words = [w for w in re.split(r"[^a-z0-9]+", folded.lower()) if w]
    slug = sep.join(words)
    if len(slug) > max_len:
        slug = slug[:max_len]
        while slug.endswith(sep):
            slug = slug[: -len(sep)]
    return slug or empty
