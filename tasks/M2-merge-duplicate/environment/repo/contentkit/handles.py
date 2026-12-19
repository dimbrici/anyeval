import re
import unicodedata


def product_handle(name: str, max_len: int = 40) -> str:
    """Turn a product name into a lowercase, underscore-separated ASCII handle."""
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    handle = re.sub(r"[^a-z0-9]+", "_", folded.lower()).strip("_")
    if len(handle) > max_len:
        handle = handle[:max_len].rstrip("_")
    return handle or "item"
