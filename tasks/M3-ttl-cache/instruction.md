# Cache lookups in `geo.lookup.Resolver`

Add a TTL cache to `Resolver`. New constructor signature (the existing one-argument form keeps working):

```python
Resolver(backend, ttl=60.0, max_size=128, clock=time.monotonic)
```

`clock` is a zero-argument callable returning the current time in seconds (tests inject a fake one). Behaviour:

1. **Caching.** `resolve(key)` still normalises the key first (`normalize_key`). A normalised key that was fetched successfully is served from the cache, with no backend call, while the entry is fresh. Keys differing only by case/whitespace share one entry.
2. **Expiry.** An entry stored at time `t` is fresh while `clock() - t < ttl`; at exactly `ttl` seconds old it is expired and the next `resolve` calls the backend again and stores the new result with a new timestamp. `ttl=None` means entries never expire.
3. **Max size.** The cache holds at most `max_size` entries. Inserting a new key into a full cache first evicts the *oldest stored* entry (by time of storing, not by last access; a cache hit does not refresh anything). A re-fetched expired key counts as newly stored. Overwriting does not evict anything else.
4. **Negative and failing lookups are not cached.** If the backend returns `None`, `resolve` returns `None` and stores nothing; if the backend raises, the exception propagates and nothing is stored.
5. **`invalidate(key)`** (key is normalised too) removes that entry and returns `True`, or returns `False` if the key was not cached.
6. **`len(resolver)`** returns the number of fresh entries currently cached (expired ones do not count and are dropped).
7. Invalid configuration raises `ValueError` at construction: `ttl` not `None` and `<= 0`, or `max_size < 1`.

`geo.config` already defines `DEFAULT_TTL` and `DEFAULT_MAX_SIZE`; use them for the defaults. `geo.service` must keep working unchanged. Existing tests must still pass.
