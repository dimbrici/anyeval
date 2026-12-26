The `slugify` function in the `textkit` package (`from textkit import slugify`) is meant to turn text into a URL slug, but its output is wrong for some inputs.

Required behaviour of `slugify(text) -> str`:
- Lowercase the input.
- Keep only ASCII letters a-z and digits 0-9. Every run of any other characters (punctuation, whitespace, symbols) becomes exactly one hyphen `-`.
- The result never starts or ends with a hyphen.
- If the input contains no letters or digits, return `""`.

Examples:
- `slugify("  Hello, World!! ")` returns `"hello-world"`
- `slugify("Python 3 rocks")` returns `"python-3-rocks"`
- `slugify("C++ & Go")` returns `"c-go"`

Fix the bug so the behaviour above holds. Keep the name and signature `slugify(text)` unchanged. The tests in `tests/` must pass with `pytest`.
