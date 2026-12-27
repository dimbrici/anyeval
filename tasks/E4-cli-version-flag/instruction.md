The `tinytool` command-line tool (package `tinytool`, run as `python -m tinytool`) needs a `--version` flag.

Required behaviour:
- `python -m tinytool --version` prints exactly one line to **stdout**: `<name> <version>`, for example `tinytool 0.3.1`, and exits with status 0.
- `<name>` is `tinytool`.
- `<version>` must come from the package attribute `tinytool.__version__`, read when the flag is handled. Changing that attribute changes the printed version.
- `--version` works on its own; it must not require a subcommand.
- The existing `hello` subcommand (`python -m tinytool hello NAME`) and `--help` keep working.

Add the flag so the behaviour above holds. The tests in `tests/` must pass with `pytest`.
