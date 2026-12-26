"""URL slug helpers."""
import re

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    """Turn text into a lowercase, hyphen-separated URL slug.

    Only ASCII letters and digits are kept; each run of any other
    characters becomes a single hyphen. The result never starts or ends
    with a hyphen, and is empty if there are no letters or digits.
    """
    return _NON_ALNUM.sub("-", text.lower()).strip("-")
