from tabular import to_csv


def test_comma_forces_quotes():
    assert to_csv([["a,b", "c"]]) == '"a,b",c\n'


def test_double_quotes_are_doubled_and_wrapped():
    assert to_csv([['say "hi"', "x"]]) == '"say ""hi""",x\n'


def test_line_feed_forces_quotes():
    assert to_csv([["line1\nline2", "z"]]) == '"line1\nline2",z\n'


def test_carriage_return_and_mixed_fields():
    assert to_csv([['x\r"y"', "a,b"]]) == '"x\r""y""","a,b"\n'


def test_plain_and_empty_fields_are_not_quoted():
    assert to_csv([["", "plain", "it's"]]) == ",plain,it's\n"
