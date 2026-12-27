import re
import unicodedata


def slugify(text: str, max_len: int = 60) -> str:
    """Turn arbitrary text into a lowercase, dash-separated ASCII slug."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    if len(slug) > max_len:
        slug = slug[:max_len].rstrip("-")
    return slug or "untitled"
