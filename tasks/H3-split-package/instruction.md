# Split `lib` into a package of focused modules

`lib/__init__.py` has grown into a single ~300-line module. Split it into the following modules **inside the `lib` package**, without breaking anything that imports it today:

| module | contents |
|---|---|
| `lib/errors.py` | `LibError`, `ParseError`, `ValidationError` |
| `lib/models.py` | `Entry`, `Timesheet`, `Summary` |
| `lib/parsing.py` | `parse_duration`, `parse_date`, `parse_tags`, `parse_entry`, `parse_timesheet`, `_split_fields`, `DEFAULT_DELIMITER` |
| `lib/formatting.py` | `format_duration`, `format_entry`, `format_timesheet`, `format_report`, `_pad` |

Requirements:

1. **Backwards compatibility.** Everything that could be imported from `lib` before still can: every name in the old `__all__`, plus `_split_fields`, `_pad`, `__version__`, and the constants `DEFAULT_DELIMITER` and `MAX_MINUTES_PER_ENTRY`. `import lib.util` and `from lib.util import slugify` keep working (`lib/util.py` stays where it is). Each object must be the *same object* from both paths (`lib.Entry is lib.models.Entry`), and each class/function's `__module__` must be the new module that defines it (e.g. `lib.models` for `Entry`).
2. **`lib/__init__.py` becomes a thin facade**: it only re-exports (imports, `__version__`, `__all__`); it must not contain any `def` or `class` statements.
3. **No circular imports.** Every submodule must be importable on its own in a fresh interpreter, in any order (`python -c "import lib.parsing"`, `import lib.formatting`, `import lib.models`, `import lib.errors`), and the graph of *module-level* imports between `lib.*` submodules must be acyclic (imports done inside a function body don't count towards that graph). `lib.errors` must not import anything else from `lib`.
4. Behaviour is unchanged: parsing, validation, formatting, error messages and `str(Entry)` / `Entry.from_line` / `Timesheet.render` all keep working exactly as before. Existing tests and `scripts/report.py` must still pass/run.
5. You may add further private modules (e.g. for constants) if you want to.
