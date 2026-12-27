import lib.util


def test_slugify():
    assert lib.util.slugify(" Hello World! ") == "hello-world"
