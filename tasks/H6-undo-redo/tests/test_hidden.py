import random

import pytest

from texted import Editor
from texted.search import replace_all


def state(e):
    return (e.text, e.cursor)


def type_str(e, s):
    for ch in s:
        e.insert(ch)


def test_basic_undo_redo_each_operation():
    e = Editor("abcdef")
    e.insert("XY")                      # cursor was 6
    assert state(e) == ("abcdefXY", 8)
    e.move_cursor(3)
    e.backspace(2)                      # "adefXY", cursor 1
    assert state(e) == ("adefXY", 1)
    e.delete(2)                         # "afXY", cursor 1
    assert state(e) == ("afXY", 1)
    e.replace(0, 3, "ZZZZ")             # "ZZZZY", cursor 4
    assert state(e) == ("ZZZZY", 4)
    assert e.undo_depth == 4 and e.redo_depth == 0
    assert e.undo() and state(e) == ("afXY", 1)
    assert e.undo() and state(e) == ("adefXY", 1)
    assert e.undo() and state(e) == ("abcdefXY", 3)
    assert e.undo() and state(e) == ("abcdef", 6)
    assert not e.undo() and state(e) == ("abcdef", 6)
    assert e.redo() and state(e) == ("abcdefXY", 8)
    assert e.redo() and state(e) == ("adefXY", 1)
    assert e.redo() and state(e) == ("afXY", 1)
    assert e.redo() and state(e) == ("ZZZZY", 4)
    assert not e.redo() and e.redo_depth == 0 and e.undo_depth == 4


def test_typing_groups_into_one_step():
    e = Editor()
    type_str(e, "hello")
    assert e.undo_depth == 1
    e.move_cursor(2)
    e.move_cursor(5)
    type_str(e, " world")
    assert e.undo_depth == 2
    assert e.undo() and state(e) == ("hello", 5)
    assert e.undo() and state(e) == ("", 0)
    assert e.redo() and state(e) == ("hello", 5)
    assert e.redo() and state(e) == ("hello world", 11)


def test_group_breakers():
    e = Editor()
    type_str(e, "ab")
    e.move_cursor(2)                    # same position still breaks the group
    type_str(e, "cd")
    assert e.undo_depth == 2
    e.insert("PASTE")                   # multi-char: own step, doesn't merge with previous
    e.insert("x")                       # ...nor with next
    e.insert("y")                       # merges with "x"
    assert e.undo_depth == 4
    assert e.undo() and e.text == "abcdPASTE"
    assert e.undo() and e.text == "abcd"
    e.insert("1")                       # undo ended the group; new step
    e.insert("2")
    assert e.undo_depth == 3
    assert e.undo() and e.text == "abcd"


def test_newline_is_its_own_step():
    e = Editor()
    type_str(e, "ab\ncd")
    assert e.undo_depth == 3            # "ab" | "\n" | "cd"
    e.undo()
    assert e.text == "ab\n"
    e.undo()
    assert state(e) == ("ab", 2)
    type_str(e, "\n\n")
    assert e.undo_depth == 3


def test_backspace_delete_replace_end_typing_group():
    e = Editor()
    type_str(e, "abc")
    e.backspace()
    type_str(e, "xy")
    assert e.undo_depth == 3
    e.replace(0, 1, "Q")
    type_str(e, "zz")
    assert e.undo_depth == 5
    e.move_cursor(0)
    e.delete()
    assert e.undo_depth == 6
    assert e.undo() and e.cursor == 0 and e.text == "Qzzbxy"


def test_noop_edits_not_recorded_and_keep_redo():
    e = Editor("abc")
    e.insert("d")
    e.undo()
    assert e.redo_depth == 1
    e.insert("")
    e.move_cursor(0)
    e.backspace()
    e.move_cursor(3)
    e.delete()
    e.replace(0, 2, "ab")
    assert state(e) == ("abc", 2)       # replace still moves the cursor
    assert e.undo_depth == 0 and e.redo_depth == 1
    assert e.redo() and state(e) == ("abcd", 4)


def test_new_edit_invalidates_redo_including_merged_typing():
    e = Editor()
    type_str(e, "abc")
    e.undo()
    assert e.redo_depth == 1
    e.insert("x")
    assert e.redo_depth == 0 and not e.redo()
    e.insert("y")                       # merges into the previous typing step
    e.undo()
    assert e.redo_depth == 1
    e.redo()
    e.move_cursor(0)
    e.insert("z")
    e.undo()
    e.delete()                          # recorded edit after undo
    assert e.redo_depth == 0


def test_max_history_drops_oldest():
    e = Editor("0123456789", max_history=3)
    for _ in range(5):
        e.backspace()
    assert e.text == "01234" and e.undo_depth == 3
    assert [e.undo() for _ in range(4)] == [True, True, True, False]
    assert e.text == "01234567"
    assert e.redo_depth == 3


def test_max_history_with_groups_and_zero():
    e = Editor(max_history=2)
    type_str(e, "aaaa")                 # one step
    e.move_cursor(0)
    type_str(e, "bbbb")                 # second step
    assert e.undo_depth == 2
    e.move_cursor(0)
    type_str(e, "c")                    # third step: drops the oldest
    assert e.undo_depth == 2
    e.undo(); e.undo()
    assert e.text == "aaaa" and not e.undo()
    z = Editor("abc", max_history=0)
    z.insert("d"); z.backspace(2)
    assert z.text == "ab" and z.undo_depth == 0 and not z.undo() and not z.redo()


def test_replace_all_single_undo_step():
    e = Editor("a-b-c-d")
    e.move_cursor(2)
    assert replace_all(e, "-", "++") == 3
    assert e.text == "a++b++c++d"
    after = e.cursor
    assert e.undo_depth == 1
    assert e.undo() and state(e) == ("a-b-c-d", 2)
    assert e.redo() and state(e) == ("a++b++c++d", after)
    assert replace_all(e, "nomatch", "x") == 0 and e.undo_depth == 1
    e.undo()
    assert replace_all(e, r"[a-d]", "", regex=True) == 4
    assert e.text == "---" and e.undo_depth == 1
    e.undo()
    assert e.text == "a-b-c-d"


def test_replace_all_does_not_merge_with_typing():
    e = Editor()
    type_str(e, "aa")
    replace_all(e, "a", "b")
    type_str(e, "z")
    assert e.undo_depth == 3
    e.undo(); e.undo()
    assert e.text == "aa"


def test_random_walk_matches_snapshots():
    rng = random.Random(12345)
    e = Editor("seed text", max_history=1000)
    snaps = [state(e)]
    for _ in range(300):
        kind = rng.choice(["paste", "bs", "del", "rep", "move"])
        if kind == "move":
            e.move_cursor(rng.randint(0, len(e.text)))
            continue
        before = state(e)
        if kind == "paste":
            e.insert(rng.choice(["ab", "xyz", "\n\n", "Q!"]))
        elif kind == "bs":
            e.backspace(rng.randint(1, 3))
        elif kind == "del":
            e.delete(rng.randint(1, 3))
        else:
            a = rng.randint(0, len(e.text)); b = rng.randint(a, len(e.text))
            e.replace(a, b, rng.choice(["", "k", "LONGER"]))
        if state(e) != before:
            snaps.append(state(e))
    assert e.text == snaps[-1][0]
    n = e.undo_depth
    for i in range(n):
        assert e.undo()
    assert e.text == "seed text"
    for _ in range(n):
        assert e.redo()
    assert e.text == snaps[-1][0]
