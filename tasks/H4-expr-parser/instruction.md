# Implement the expression evaluator

`calc.evaluator.evaluate(text, variables=None)` currently raises `NotImplementedError`. Implement it (and re-export stays `calc.evaluate`). **Do not use `eval`, `exec`, `ast.literal_eval`, `compile` or similar.** Standard library only.

## Language

- **Numbers**: `12` (int), `3.5`, `.5` (float; digits-dot-digits or dot-digits; a trailing dot like `2.` is *not* a number). No exponent notation, no hex.
- **Names**: `[A-Za-z_][A-Za-z0-9_]*`. A name not followed by `(` is a variable looked up in `variables` (a dict name -> int/float). A name followed by `(` is a function call; functions and variables are separate namespaces (a variable may be called `max`).
- **Functions**: `min(a, b, ...)`, `max(a, b, ...)` (at least 1 argument), `abs(x)` (exactly 1), `round(x)` or `round(x, ndigits)`. `round` is Python's `round` (banker's rounding; `round(x)` returns an int). `ndigits` must be an `int` value, otherwise error (see below).
- **Operators**, from lowest to highest precedence:
  1. binary `+` `-` (left-associative)
  2. binary `*` `/` `%` (left-associative) — Python semantics; `/` is true division and always returns a float; `%` follows Python's sign rules
  3. unary `+` `-` (may be repeated: `--3` is 3)
  4. `**` (right-associative; its right operand may be a unary expression: `2 ** -1` is 0.5)
  So `-2 ** 2` is `-4`, `2 ** 3 ** 2` is `512`, `(-2) ** 2` is `4`, and `2 ** -2 ** 2` is `2 ** (-(2 ** 2))` = `0.0625`.
- Parentheses group. Whitespace (space, tab, newline) is ignored between tokens.
- Results: int arithmetic stays int (`+ - * % **` with int operands and a non-negative int exponent); anything involving a float, `/`, or a negative exponent gives float.

## Errors

Every error is a `calc.errors.ParseError(position, message)`; `position` is the 0-based index in `text` of the start of the offending token, or `len(text)` for end of input. Messages are exact:

| situation | position | message |
|---|---|---|
| character that starts no token (e.g. `$`, `&`, a lone `.`) | that char | `unexpected character '$'` |
| any token where it can't appear (`1 2`, `*3`, `1+)`, `max(1,)`) | the token | `unexpected '<token text>'` (e.g. `unexpected '2'`, `unexpected '*'`, `unexpected ')'`; for numbers the token text is as written, so `1.2.3` fails at position 3 with `unexpected '.3'`) |
| input ends where an operand is needed (`""`, `   `, `1+`, `2*`, `-`) | `len(text)` | `unexpected end of input` |
| missing closing paren of a group (`(1+2`, `(1+2 3`) | the offending token, or `len(text)` at end | `expected ')'` |
| inside a call's argument list, after an argument, the next token is neither `,` nor `)` (`max(1 2)`, `max(1,2`) | the token, or `len(text)` at end | `expected ',' or ')'` |
| unknown function | the function name | `unknown function 'foo'` |
| undefined variable | the name | `undefined variable 'x'` |
| wrong argument count | the function name | `abs() takes exactly 1 argument`, `min() takes at least 1 argument` / `max() takes at least 1 argument`, `round() takes 1 or 2 arguments` |
| `round` with non-int `ndigits` (e.g. `round(1.5, 0.5)`) | the start of the second argument | `round() digits must be an integer` |
| division or modulo by zero (`/`, `%`; also `0 ** -1`) | the operator token (`/`, `%` or `**`) | `division by zero` |
| float overflow (e.g. `10.0 ** 1000`, `2.0 ** 5000`) | the `**` token | `numeric overflow` |
| result would be complex (`(-8) ** 0.5`) | the `**` token | `result is not a real number` |

Ordering rules:

1. The whole text is tokenized first: an illegal character anywhere is reported (as above) even if a syntax error occurs earlier in the text. So `* $` fails at position 2 with `unexpected character '$'`.
2. The whole text is then parsed before anything is evaluated: syntax errors win over evaluation errors (`1/0 +` is `unexpected end of input` at position 5).
3. Evaluation errors (unknown function, undefined variable, arity, `round` digits, arithmetic errors) are then reported for the first failing step in evaluation order: operands left to right and before their operator; for a call, the function name is checked (unknown function, then arity) before the arguments are evaluated, and the arguments are evaluated left to right before the function is applied.
