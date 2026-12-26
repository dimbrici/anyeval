from typing import Iterator


def iter_pages(client, path: str, max_pages: int = 100) -> Iterator[dict]:
    """Yield JSON pages, following the 'next' path in each page until it is null/absent."""
    seen = 0
    while path and seen < max_pages:
        page = client.get_json(path)
        yield page
        seen += 1
        path = page.get("next")


def collect(client, path: str, key: str = "items") -> list:
    out = []
    for page in iter_pages(client, path):
        out.extend(page.get(key, []))
    return out
