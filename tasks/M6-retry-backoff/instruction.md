# Retry with exponential backoff in `httpwrap.client.Client`

Add a new module `httpwrap/retry.py` with

```python
@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3      # total attempts, including the first one
    base: float = 0.5          # delay before the first retry, seconds
    factor: float = 2.0
    max_delay: float | None = None
```

and extend the client constructor to `Client(transport, base_url="", default_headers=None, retry=None, sleep=time.sleep)`. `retry` is a `RetryPolicy` or `None`; `sleep` is a callable taking seconds (tests inject a recorder; the client must call it as `sleep(seconds)` and never sleep any other way). There is no jitter.

Behaviour of `Client.request` (hence `get`/`post`/`get_json`) when `retry` is set:

1. A response with status **500-599**, or a `ConnectionFailed` raised by the transport, is retried until `max_attempts` attempts have been made in total. Any other outcome is returned or raised immediately without a retry: 2xx/3xx responses, **all 4xx responses** (including 408 and 429; they raise `HTTPStatusError` as today), and any other exception type.
2. The delay before retry number `n` (`n = 1` for the first retry) is `base * factor ** (n - 1)`, capped at `max_delay` when that is not `None`.
3. If the failed response is a 5xx carrying a `Retry-After` header (name matched case-insensitively) whose value is a non-negative integer number of seconds (surrounding whitespace allowed), that many seconds are used **instead of** the computed delay and are not capped by `max_delay`. Any other `Retry-After` value (HTTP-date, garbage, negative) is ignored and the computed delay is used.
4. No sleep happens after the final attempt. When attempts run out, the last outcome surfaces exactly as it would without retry: `HTTPStatusError` carrying the last response for 5xx, or the last `ConnectionFailed` instance. If a retry succeeds, its response is returned.
5. Each attempt is a fresh `transport.send` with the same method, url, merged headers and body.
6. `retry=None` keeps today's behaviour: one attempt, `sleep` never called.
7. `RetryPolicy` validates on construction: `ValueError` if `max_attempts < 1`, `base < 0`, `factor < 1`, or `max_delay` is not `None` and `< 0`.

Existing tests must still pass.
