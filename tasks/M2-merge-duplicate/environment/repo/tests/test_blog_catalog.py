from contentkit.blog import Post, post_url, unique_slugs
from contentkit.catalog import build_catalog, find


def test_post_url():
    assert post_url(Post("Why Tests Matter")) == "https://blog.example.com/posts/why-tests-matter/"


def test_unique_slugs():
    posts = [Post("Hi"), Post("hi!"), Post("Other")]
    assert unique_slugs(posts) == ["hi", "hi-2", "other"]


def test_catalog_roundtrip():
    cat = build_catalog([{"name": "Red Mug", "price": 5}])
    assert find(cat, "red  mug")["handle"] == "red_mug"
