"""Line / column helpers."""


def line_starts(text):
    starts = [0]
    for i, ch in enumerate(text):
        if ch == "\n":
            starts.append(i + 1)
    return starts


def offset_to_linecol(text, offset):
    if not 0 <= offset <= len(text):
        raise IndexError(offset)
    starts = line_starts(text)
    line = 0
    for i, s in enumerate(starts):
        if s <= offset:
            line = i
    return line, offset - starts[line]


def linecol_to_offset(text, line, col):
    starts = line_starts(text)
    if not 0 <= line < len(starts):
        raise IndexError(line)
    end = starts[line + 1] - 1 if line + 1 < len(starts) else len(text)
    return starts[line] + min(col, end - starts[line])


def line_text(text, line):
    return text.split("\n")[line]
