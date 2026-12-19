from pager import paginate


def test_partial_last_page_is_returned():
    assert paginate(list(range(7)), 3, 3) == [6]


def test_partial_last_page_tuple_input_returns_list():
    result = paginate((1, 2, 3, 4, 5), 3, 2)
    assert result == [5]
    assert isinstance(result, list)


def test_size_larger_than_list():
    assert paginate(list(range(3)), 1, 10) == [0, 1, 2]


def test_exact_multiple_has_no_extra_page():
    items = list(range(6))
    assert paginate(items, 2, 3) == [3, 4, 5]
    assert paginate(items, 3, 3) == []


def test_page_past_end_is_empty():
    assert paginate(list(range(7)), 4, 3) == []
