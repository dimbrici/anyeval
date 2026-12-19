from textkit import slugify


def test_simple_words():
    assert slugify("Hello World") == "hello-world"


def test_digits_are_kept():
    assert slugify("Python 3 rocks") == "python-3-rocks"
