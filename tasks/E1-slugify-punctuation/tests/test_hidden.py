from textkit import slugify


def test_leading_and_trailing_space_and_punctuation():
    assert slugify("  Hello, World!! ") == "hello-world"


def test_only_punctuation_and_space_gives_empty_string():
    assert slugify("!!! ??? ") == ""


def test_repeated_separators_collapse():
    assert slugify("--a__b--") == "a-b"


def test_mixed_whitespace_is_one_hyphen():
    assert slugify("Multiple   spaces\tand\ttabs") == "multiple-spaces-and-tabs"


def test_symbols_and_plus_signs():
    assert slugify("C++ & Go") == "c-go"
