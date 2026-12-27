`to_csv(rows)` in the `tabular` package (`from tabular import to_csv`) turns rows into CSV text. It does not escape fields, so values containing special characters produce broken output.

Make it follow RFC 4180 quoting:
- Convert each field with `str()`, as it does today.
- A field that contains a comma, a double quote, a carriage return or a line feed must be wrapped in double quotes, and every double quote inside it doubled (`"` becomes `""`).
- Any other field is written unchanged: no quotes are added, including for empty fields.
- Keep the existing record separator: each record is followed by a single `\n` (line feed), including the last one. Do not use `\r\n`.

Examples:
- `to_csv([["a,b", "c"]])` returns `'"a,b",c\n'`
- `to_csv([['say "hi"', "x"]])` returns `'"say ""hi""",x\n'`
- `to_csv([["line1\nline2", "z"]])` returns `'"line1\nline2",z\n'` (the field contains a real line feed)

Fix the writer so the behaviour above holds, keeping the name `to_csv(rows)`. The tests in `tests/` must pass with `pytest`.
