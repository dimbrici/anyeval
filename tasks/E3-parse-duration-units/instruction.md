`parse_duration(text)` in the `durations` package (`from durations import parse_duration`) converts a duration string into a whole number of seconds. It currently only accepts lowercase units in the fixed order h, m, s.

Make it accept:
- The units `h` (hours), `m` (minutes) and `s` (seconds) in **any letter case**: `"90S"`, `"2H"` and `"1h30M"` are all valid.
- The units in **any order**: `"1h30m"` and `"30m1h"` are both valid and both mean 5400 seconds.
- One or more parts, each a number followed by a unit letter, with no spaces. Examples:
  - `parse_duration("1h30m")` returns `5400`
  - `parse_duration("90S")` returns `90`
  - `parse_duration("2H")` returns `7200`
  - `parse_duration("1h30m15s")` returns `5415`
- Each unit may appear at most once. A repeated unit such as `"1h1h"` raises `ValueError`.

Anything else raises `ValueError`: the empty string, a number with no unit (`"10"`), a unit other than h/m/s (`"1x"`), a decimal (`"1.5h"`), or a space (`"1 h"`).

Return an `int`. Fix the function so the behaviour above holds, keeping the name `parse_duration(text)`. The tests in `tests/` must pass with `pytest`.
