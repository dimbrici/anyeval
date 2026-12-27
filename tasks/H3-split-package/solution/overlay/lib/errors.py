"""Exceptions raised by the library."""


class LibError(Exception):
    """Base class for all errors raised by this library."""


class ParseError(LibError):
    def __init__(self, reason, line_no=None, text=None):
        self.reason = reason
        self.line_no = line_no
        self.text = text
        where = f" (line {line_no})" if line_no is not None else ""
        super().__init__(f"{reason}{where}")


class ValidationError(LibError):
    def __init__(self, field, reason):
        self.field = field
        self.reason = reason
        super().__init__(f"{field}: {reason}")
