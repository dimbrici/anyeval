from contentkit.blog import Post
from contentkit.sitemap import render_sitemap, sitemap_lines
from contentkit.text import title_case, truncate_words


def test_truncate_words():
    assert truncate_words("short", 10) == "short"
    assert truncate_words("the quick brown fox jumps", 15) == "the quick..."


def test_title_case():
    assert title_case("the art of war") == "The Art of War"


def test_sitemap():
    lines = sitemap_lines([Post("Hello World"), Post("hello world!")])
    assert lines[0] == "https://blog.example.com/posts/hello-world/\tHello World"
    assert lines[1].startswith("https://blog.example.com/posts/hello-world-2/")
    assert render_sitemap([]) == "\n"
