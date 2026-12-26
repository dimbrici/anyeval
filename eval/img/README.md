# eval-plain image

`Dockerfile.plain` builds `eval-plain`: Python 3.12, Node, pi, the Command Code provider and pi-meter. It is the plain-pi arm of a comparison, and the base of any image that adds a harness on top.

The pi-meter version is pinned here (`PI_METER_TAG`) and nowhere else: images built `FROM eval-plain` inherit it.

## Build

`python -m anyeval.run` builds `eval-plain` by itself when Docker does not have it and a task of the job starts from it: `FROM eval-plain` in its `environment/Dockerfile`, or `docker_image = "eval-plain"` in its `task.toml`. It looks at local tasks and local datasets, on the local Docker environment only, and it needs a source checkout of anyeval.

An image that exists is never rebuilt. **To pick up a pin change**, remove the tag with `docker image rm eval-plain:latest`; the next run builds it. anyeval prints a line when the image no longer matches `Dockerfile.plain`, or when it cannot tell because you built it yourself.

To build it yourself, from the repository root:

```bash
docker build -t eval-plain -f eval/img/Dockerfile.plain eval/img
```

A harness image is built after this one. black-museum's `eval-bm` is described in its `evals/image/README.md`.

pi-meter 0.5.0 or later matters for trials with a time limit: it writes each span to disk as the step ends, so `pi-meter flush` can still send the spans of a killed run. 0.5.1 or later matters for long conversations: it counts pi's compaction summary calls in the run totals.
