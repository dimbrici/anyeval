# Add a token-bucket rate limiter to shipdesk

Add rate limiting to the `shipdesk` project and wire it into its three call sites.

## New module `shipdesk/ratelimit.py`

- `class RateLimited(ShipDeskError)` with attribute `retry_after` (float, seconds until the request would succeed). `str(exc)` should mention the retry time.
- `class RateLimiter(capacity, refill_rate, clock=time.monotonic)`
  - `capacity`: maximum tokens a bucket holds; `refill_rate`: tokens added per second. Raise `ValueError` if either is `<= 0`.
  - Buckets are **per key** (any hashable) and created lazily; a new bucket starts **full**. Keys never affect each other.
  - Refill is continuous: tokens = `min(capacity, tokens + elapsed * refill_rate)`, computed from the injected `clock()` (a zero-argument callable returning seconds). If the clock goes backwards, do not remove tokens.
  - `acquire(key, cost=1)`: if the bucket has at least `cost` tokens, deduct them and return `None`. Otherwise deduct nothing and raise `RateLimited(retry_after)` with `retry_after = (cost - tokens) / refill_rate`. If `cost > capacity` raise `ValueError` (it could never succeed). `cost <= 0` is also a `ValueError`.
  - `tokens(key)`: current (refilled) token count for a key, as a float, without consuming anything.

## Wiring

All three accept an optional `limiter` (default `None` = unlimited, behaviour unchanged).

1. **API client**: `ApiClient(transport, account=None, limiter=None)`. Every public method (`get_order`, `list_orders`, `create_order`, `ship_order`) consumes one token under the key `"api:<account>"` *before* contacting the transport. If limited, `RateLimited` propagates to the caller and the transport must not be called.
2. **CLI**: `cli.main(argv=None, client=None, out=None, err=None, limiter=None)`. Each command invocation consumes one token under the key `"cli:<command>"` (e.g. `"cli:fetch"`) before doing any work. When limited, print `rate limited: retry after <retry_after:.1f>s` to `err`, write nothing to `out`, make no client call, and return exit code `75`.
3. **Worker**: `Worker(client, queue, limiter=None)`. Before running a job, `run_once` consumes one token under the key `"worker:<job kind>"`. If limited, the job must stay at the **front** of the queue (use `JobQueue.push_front`), nothing is added to `results` or `failures`, `run_once` returns `"deferred"`, and `worker.retry_after` is set to the exception's `retry_after`. A successful run returns `"done"` as before. `run_until_idle` must stop (not spin) as soon as a run is deferred, and return the number of jobs completed in that call.

Note the worker's client may itself have a limiter; a `RateLimited` raised by the client during a job also counts as deferral (job back at the front of the queue, `"deferred"`), but a token already spent by the worker's own limiter is not refunded.

Keep existing tests passing.
