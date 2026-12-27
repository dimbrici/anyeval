from typing import Iterable

from .blog import Post, post_url, unique_slugs
from .text import truncate_words


def sitemap_lines(posts: Iterable[Post]) -> list:
    """One 'url<TAB>title' line per post, using collision-free slugs."""
    posts = list(posts)
    slugs = unique_slugs(posts)
    base = post_url(Post("x")).rsplit("/posts/", 1)[0]
    return [f"{base}/posts/{slug}/\t{truncate_words(p.title, 40)}" for p, slug in zip(posts, slugs)]


def render_sitemap(posts: Iterable[Post]) -> str:
    return "\n".join(sitemap_lines(posts)) + "\n"
