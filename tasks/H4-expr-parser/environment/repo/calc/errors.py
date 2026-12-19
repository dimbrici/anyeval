class ParseError(Exception):
    """Raised for any problem with an expression, syntactic or numeric.

    ``position`` is the 0-based index into the source text of the offending
    token (or ``len(text)`` for "end of input").
    """

    def __init__(self, position, message):
        super().__init__(f"{message} at position {position}")
        self.position = position
        self.message = message
