from tabular import to_csv


def test_plain_rows():
    assert to_csv([["a", "b"], ["1", "2"]]) == "a,b\n1,2\n"


def test_numbers_are_converted():
    assert to_csv([[1, 2.5]]) == "1,2.5\n"
