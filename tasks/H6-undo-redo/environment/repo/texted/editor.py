"""The editor core: text + cursor + edit operations."""


class Editor:
    def __init__(self, text="", max_history=100):
        self.text = text
        self.cursor = len(text)
        self.max_history = max_history   # reserved for undo support

    # ------------------------------------------------------------ cursor
    def move_cursor(self, pos):
        """Move the cursor to ``pos`` (0..len(text)); IndexError otherwise."""
        if not 0 <= pos <= len(self.text):
            raise IndexError(f"cursor {pos} outside 0..{len(self.text)}")
        self.cursor = pos

    # ------------------------------------------------------------ edits
    def _splice(self, start, end, new):
        self.text = self.text[:start] + new + self.text[end:]

    def insert(self, s):
        """Insert ``s`` at the cursor; the cursor ends up after it."""
        if not s:
            return
        self._splice(self.cursor, self.cursor, s)
        self.cursor += len(s)

    def backspace(self, count=1):
        """Delete up to ``count`` characters before the cursor."""
        count = min(count, self.cursor)
        if count <= 0:
            return
        self._splice(self.cursor - count, self.cursor, "")
        self.cursor -= count

    def delete(self, count=1):
        """Delete up to ``count`` characters after the cursor (cursor stays)."""
        count = min(count, len(self.text) - self.cursor)
        if count <= 0:
            return
        self._splice(self.cursor, self.cursor + count, "")

    def replace(self, start, end, s):
        """Replace ``text[start:end]`` with ``s``; cursor ends after ``s``."""
        if not 0 <= start <= end <= len(self.text):
            raise IndexError("bad range")
        self._splice(start, end, s)
        self.cursor = start + len(s)
