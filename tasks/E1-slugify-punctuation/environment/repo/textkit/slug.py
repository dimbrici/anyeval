"""URL slug helpers."""
import re

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    """Turn text into a lowercase, hyphen-separated URL slug.

    Only ASCII letters and digits are kept; each run of any other
    characters becomes a single hyphen.
    """
    return _NON_ALNUM.sub("-", text.lower())
