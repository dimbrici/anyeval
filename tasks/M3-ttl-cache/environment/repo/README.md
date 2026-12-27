# geo

Resolve hostnames/IPs to location records through a pluggable backend.

- `geo.backend`  backends (a dict-backed fake for tests and demos)
- `geo.lookup`   `Resolver`: key normalisation + backend call
- `geo.service`  `describe()` builds display strings from resolver results
- `geo.config`   defaults
