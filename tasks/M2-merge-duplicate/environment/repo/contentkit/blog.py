from dataclasses import dataclass
from typing import Iterable

from .slug import slugify

BASE_URL = "https://blog.example.com"


@dataclass
class Post:
    title: str
    author: str = "anon"


def post_slug(post: Post) -> str:
    return slugify(post.title)


def post_url(post: Post) -> str:
    return f"{BASE_URL}/posts/{post_slug(post)}/"


def unique_slugs(posts: Iterable[Post]) -> list:
    """Slugs for posts, suffixing -2, -3 ... on collisions."""
    seen = {}
    out = []
    for post in posts:
        base = post_slug(post)
        n = seen.get(base, 0) + 1
        seen[base] = n
        out.append(base if n == 1 else f"{base}-{n}")
    return out
