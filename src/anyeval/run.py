"""Run a Harbor job with one trace per trial.

    OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:5000 \
    OTEL_EXPORTER_OTLP_HEADERS=x-mlflow-experiment-id=1 \
    python -m anyeval.run job.yaml --label arm=bm --label harness_version=1a2b3c4

job.yaml is a plain Harbor JobConfig (the same file `harbor run -c` takes). The
Harbor CLI cannot register trial hooks, so anyeval creates the job itself. Agents
join a trial's trace through their adapter (see anyeval.agents.pi). When the endpoint
is MLflow, each trial also gets a readable name and totals in MLflow's trace list, plus
the `--label` pairs (see anyeval.tracing.mlflow_labels).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from anyeval.tracing.mlflow_labels import MlflowLabels
from anyeval.tracing.trial_trace import TrialTrace


async def _create_harbor_job(config: Any) -> Any:
    from harbor.job import Job

    return await Job.create(config)


async def run_job(
    config: Any,
    tracer_provider: Any,
    *,
    create_job: Callable[[Any], Awaitable[Any]] = _create_harbor_job,
    labels: MlflowLabels | None = None,
) -> Any:
    job = await create_job(config)
    TrialTrace(tracer_provider.get_tracer("anyeval")).attach(job)
    if labels is not None:  # after TrialTrace, which opens the trace they describe
        job.on_trial_started(labels.on_start)
        job.on_trial_ended(labels.on_end)
    try:
        return await job.run()
    finally:
        tracer_provider.force_flush()


def _tracer_provider() -> Any:
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": "anyeval"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    return provider


def parse_labels(pairs: Sequence[str]) -> dict[str, str]:
    for pair in pairs:
        if "=" not in pair:
            raise ValueError(f"--label takes key=value, not {pair!r}")
    return dict(pair.split("=", 1) for pair in pairs)


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] = os.environ) -> int:
    parser = argparse.ArgumentParser(prog="anyeval.run", description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path, help="Harbor JobConfig as YAML or JSON")
    parser.add_argument("--label", action="append", default=[], metavar="KEY=VALUE", help="tag each trial in MLflow")
    args = parser.parse_args(argv)

    if not (env.get("OTEL_EXPORTER_OTLP_ENDPOINT") or env.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")):
        print("anyeval: set OTEL_EXPORTER_OTLP_ENDPOINT, or the trial root spans go nowhere", file=sys.stderr)
        return 2
    try:
        extra = parse_labels(args.label)
    except ValueError as error:
        print(f"anyeval: {error}", file=sys.stderr)
        return 2

    import yaml
    from harbor.models.job.config import JobConfig

    config = JobConfig.model_validate(yaml.safe_load(args.config.read_text()))
    asyncio.run(run_job(config, _tracer_provider(), labels=MlflowLabels.from_env(env, extra)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
