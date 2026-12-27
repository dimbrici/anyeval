# Pagination for `tasklog list`

Add `--page N` and `--page-size N` options to `list` (after the sub-command, combinable with `--status`).

- With **neither** option, output is exactly what it is today: every task, no footer.
- With **either** option, the missing one defaults to `--page 1` / `--page-size 10`. Filtering by `--status` happens first, then the filtered tasks (ordered by id as today) are sliced into pages of `page-size`. Print the usual table header and only the rows of the requested page, followed by a final footer line `page X of Y` (e.g. `page 2 of 3`), where `Y = ceil(total / page_size)` and is `1` when there are no tasks. An empty result prints `No tasks.` followed by the footer `page 1 of 1`.
- Validation. On any of these errors, print a one-line message starting with `error:` to **stderr** that mentions the offending option name (`--page` or `--page-size`), print nothing to stdout, and exit with code **2**:
  - `--page` less than 1, or `--page-size` less than 1 or greater than 100;
  - `--page` greater than `Y` (for example page 4 of 3). Page 1 is always valid, even for an empty result;
  - a non-integer value for either option (argparse's own usage error is fine here, it already exits 2 with a message on stderr naming the option).
- Other commands, exit codes and output formats are unchanged. Existing tests must still pass.
