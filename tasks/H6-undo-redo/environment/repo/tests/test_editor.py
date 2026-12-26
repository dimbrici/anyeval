import pytest

from texted import Editor


def test_insert_and_cursor():
    e = Editor()
    e.insert("hello")
    e.move_cursor(2)
    e.insert("XY")
    assert (e.text, e.cursor) == ("heXYllo", 4)


def test_backspace_delete_replace():
    e = Editor("abcdef")
    e.backspace(2)
    assert (e.text, e.cursor) == ("abcd", 4)
    e.move_cursor(1)
    e.delete(2)
    assert (e.text, e.cursor) == ("ad", 1)
    e.replace(0, 2, "xyz")
    assert (e.text, e.cursor) == ("xyz", 3)
    with pytest.raises(IndexError):
        e.move_cursor(10)
