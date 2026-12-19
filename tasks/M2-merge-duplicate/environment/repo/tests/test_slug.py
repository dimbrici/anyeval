from contentkit.slug import slugify


def test_basic():
    assert slugify("Hello, World!") == "hello-world"


def test_accents_and_empty():
    assert slugify("Crème brûlée") == "creme-brulee"
    assert slugify("!!!") == "untitled"
