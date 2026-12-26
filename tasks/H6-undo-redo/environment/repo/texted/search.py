"""Search and replace on top of the Editor API."""
import re


def find_all(editor, pattern, regex=False):
    rx = re.compile(pattern if regex else re.escape(pattern))
    return [m.span() for m in rx.finditer(editor.text) if m.end() > m.start()]


def replace_all(editor, pattern, replacement, regex=False):
    """Replace every match; returns how many were replaced."""
    spans = find_all(editor, pattern, regex)
    for start, end in reversed(spans):
        editor.replace(start, end, replacement)
    return len(spans)
