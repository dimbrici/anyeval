from pager import paginate


def test_full_pages():
    items = list(range(10))
    assert paginate(items, 1, 5) == [0, 1, 2, 3, 4]
    assert paginate(items, 2, 5) == [5, 6, 7, 8, 9]


def test_page_past_end_is_empty():
    assert paginate(list(range(4)), 3, 2) == []
