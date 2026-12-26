"""The editor core: text + cursor + edit operations, with undo/redo."""


class _Step:
    __slots__ = ("ops", "before", "after", "typing")

    def __init__(self, before):
        self.ops = []          # (start, removed, inserted)
        self.before = before   # cursor before the step
        self.after = before    # cursor after the step
        self.typing = False


class Editor:
    def __init__(self, text="", max_history=100):
        self.text = text
        self.cursor = len(text)
        self.max_history = max_history
        self._undo = []
        self._redo = []
        self._typing_end = None
        self._open = None      # step being built by begin_group()

    # ------------------------------------------------------------ cursor
    def move_cursor(self, pos):
        """Move the cursor to ``pos`` (0..len(text)); IndexError otherwise."""
        if not 0 <= pos <= len(self.text):
            raise IndexError(f"cursor {pos} outside 0..{len(self.text)}")
        self.cursor = pos
        self._typing_end = None

    # ------------------------------------------------------------ history
    @property
    def undo_depth(self):
        return len(self._undo)

    @property
    def redo_depth(self):
        return len(self._redo)

    def _push(self, step):
        self._redo.clear()
        if self.max_history <= 0:
            return
        self._undo.append(step)
        del self._undo[:-self.max_history]

    def begin_group(self):
        self._typing_end = None
        self._open = _Step(self.cursor)

    def end_group(self):
        step, self._open = self._open, None
        if step.ops:
            step.after = self.cursor
            self._push(step)

    def _apply(self, start, removed, inserted):
        self.text = self.text[:start] + inserted + self.text[start + len(removed):]

    def undo(self):
        if not self._undo:
            return False
        step = self._undo.pop()
        for start, removed, inserted in reversed(step.ops):
            self.text = self.text[:start] + removed + self.text[start + len(inserted):]
        self.cursor = step.before
        self._redo.append(step)
        self._typing_end = None
        return True

    def redo(self):
        if not self._redo:
            return False
        step = self._redo.pop()
        for start, removed, inserted in step.ops:
            self._apply(start, removed, inserted)
        self.cursor = step.after
        self._undo.append(step)
        self._typing_end = None
        return True

    # ------------------------------------------------------------ edits
    def _edit(self, start, end, new, cursor_after, typing=False):
        """Apply a text change and record it.  Returns False if nothing changed."""
        removed = self.text[start:end]
        before = self.cursor
        if removed == new:
            self.cursor = cursor_after
            self._typing_end = None
            return False
        self._apply(start, removed, new)
        self.cursor = cursor_after
        if self._open is not None:
            self._open.ops.append((start, removed, new))
            return True
        if (typing and self._typing_end == before and self._undo
                and self._undo[-1].typing and self.max_history > 0):
            top = self._undo[-1]
            s0, _, ins = top.ops[0]
            top.ops[0] = (s0, "", ins + new)
            top.after = cursor_after
            self._redo.clear()
            self._typing_end = cursor_after
            return True
        step = _Step(before)
        step.ops.append((start, removed, new))
        step.after = cursor_after
        step.typing = typing
        self._push(step)
        self._typing_end = cursor_after if typing else None
        return True

    def _typing_flag(self, s):
        return len(s) == 1 and s != "\n"

    def insert(self, s):
        """Insert ``s`` at the cursor; the cursor ends up after it."""
        if not s:
            return
        self._edit(self.cursor, self.cursor, s, self.cursor + len(s), typing=self._typing_flag(s))

    def backspace(self, count=1):
        """Delete up to ``count`` characters before the cursor."""
        count = min(count, self.cursor)
        if count <= 0:
            return
        self._edit(self.cursor - count, self.cursor, "", self.cursor - count)

    def delete(self, count=1):
        """Delete up to ``count`` characters after the cursor (cursor stays)."""
        count = min(count, len(self.text) - self.cursor)
        if count <= 0:
            return
        self._edit(self.cursor, self.cursor + count, "", self.cursor)

    def replace(self, start, end, s):
        """Replace ``text[start:end]`` with ``s``; cursor ends after ``s``."""
        if not 0 <= start <= end <= len(self.text):
            raise IndexError("bad range")
        self._edit(start, end, s, start + len(s))
