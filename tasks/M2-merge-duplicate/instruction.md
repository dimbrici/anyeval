# Merge the duplicated slug/handle logic

`contentkit/slug.py::slugify` and `contentkit/handles.py::product_handle` are near-duplicates: both ASCII-fold, lowercase, collapse runs of non-alphanumerics into one separator, strip separators from the ends, truncate to a maximum length (without leaving a trailing separator) and fall back to a placeholder when the result is empty. They differ only in separator, default length and placeholder.

Refactor so the logic lives in exactly one place, **`contentkit.slug.slugify`**, whose new signature is:

```python
def slugify(text: str, max_len: int = 60, sep: str = "-", empty: str = "untitled") -> str
```

- `sep` is the separator used between runs (any non-empty string, including regex-special characters such as `"."`); `empty` is returned when nothing is left after normalisation. Existing calls `slugify(text)` / `slugify(text, n)` behave exactly as before.
- `contentkit.handles.product_handle(name, max_len=40)` keeps its public signature and its current behaviour for every input (underscore separator, placeholder `"item"`, default max length 40), but must now only delegate to `slugify`: its body is a single `return slugify(...)` statement, and `contentkit/handles.py` must no longer import `re` or `unicodedata`.
- After the change, the ASCII-folding code (`unicodedata.normalize`) must appear in exactly one module of the package.
- `contentkit.blog` and `contentkit.catalog` must keep working unchanged for their callers. Existing tests must still pass.
