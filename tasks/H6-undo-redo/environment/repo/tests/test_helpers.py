from texted import Editor
from texted.lines import linecol_to_offset, offset_to_linecol
from texted.search import find_all, replace_all


def test_linecol():
    t = "ab\ncde\n"
    assert offset_to_linecol(t, 4) == (1, 1)
    assert linecol_to_offset(t, 1, 99) == 6


def test_replace_all():
    e = Editor("a-b-c")
    assert find_all(e, "-") == [(1, 2), (3, 4)]
    assert replace_all(e, "-", "++") == 2
    assert e.text == "a++b++c"
