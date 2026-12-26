# eval-plain image

`Dockerfile.plain` builds `eval-plain`: Python 3.12, Node, pi, the Command Code provider and pi-meter. It is the plain-pi arm of a comparison, and the base of any image that adds a harness on top.

The pi-meter version is pinned here (`PI_METER_TAG`) and nowhere else: images built `FROM eval-plain` inherit it.

## Build

From the repository root:

```bash
docker build -t eval-plain -f eval/img/Dockerfile.plain eval/img
```

A harness image is built after this one. black-museum's `eval-bm` is described in its `evals/image/README.md`.

pi-meter 0.5.0 or later matters for trials with a time limit: it writes each span to disk as the step ends, so `pi-meter flush` can still send the spans of a killed run. 0.5.1 or later matters for long conversations: it counts pi's compaction summary calls in the run totals.
