# Support TOML config files

`appconf.loader.load_config(path, environ)` currently reads INI files only. Add TOML support using the standard library `tomllib`, keeping INI working.

- **Format detection is by file extension, case-insensitive**: a path ending in `.toml` is parsed as TOML; every other path is parsed as INI exactly as today. `path` may be a `str` or a `pathlib.Path`.
- A TOML file uses the same sections and keys as INI (`[server]`, `port = 9000`, ...). Unknown top-level tables and unknown keys are ignored, like for INI, and so are nested sub-tables of a known section (e.g. `[server.tls]`).
- **Types.** TOML values are already typed and must not be string-coerced. A value must match the type of the corresponding default: `bool` for bool defaults, `int` for int defaults, `float` (a TOML integer is accepted and converted to `float`) for float defaults, `str` for str defaults. A TOML `true` is **not** a valid int; a TOML integer is not a valid bool. A mismatch raises `ConfigError` whose message starts with the dotted key and names both types, e.g. `server.port: expected int, got str`.
- **Errors.** A missing file raises `ConfigError("config file not found: <path>")` as today for INI. Invalid TOML syntax raises `ConfigError` whose message contains the path (do not leak `tomllib.TOMLDecodeError`).
- **Precedence is unchanged:** defaults < file < environment variables, whichever file format is used. Environment values are still strings coerced by the default's type with their existing error messages.
- Keep the code organised sensibly (e.g. a new `appconf/toml_loader.py`); `load_config`'s signature and the existing tests must keep working.
