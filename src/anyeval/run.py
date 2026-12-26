"""Run a Harbor job with one trace per trial.

    OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:5000 \
    OTEL_EXPORTER_OTLP_HEADERS=x-mlflow-experiment-id=1 \
    OTEL_RESOURCE_ATTRIBUTES=arm=harness,harness_version=1a2b3c4 \
    python -m anyeval.run job.yaml

job.yaml is a plain Harbor JobConfig (the same file `harbor run -c` takes). The
Harbor CLI cannot register trial hooks, so anyeval creates the job itself. Agents
join a trial's trace through their adapter (see anyeval.agents.pi). The labels in
OTEL_RESOURCE_ATTRIBUTES are optional; MLflow shows each one as a column of its trace list.
A missing eval-plain image is built first when a task of the job starts from it (see anyeval.images).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from anyeval.images import ImageError, ensure_eval_plain
from anyeval.tracing.trial_trace import TrialTrace


async def _create_harbor_job(config: Any) -> Any:
    from harbor.job import Job

    return await Job.create(config)


async def run_job(
    config: Any,
    tracer_provider: Any,
    *,
    create_job: Callable[[Any], Awaitable[Any]] = _create_harbor_job,
) -> Any:
    job = await create_job(config)
    TrialTrace(tracer_provider.get_tracer("anyeval")).attach(job)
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


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] = os.environ) -> int:
    parser = argparse.ArgumentParser(prog="anyeval.run", description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path, help="Harbor JobConfig as YAML or JSON")
    args = parser.parse_args(argv)

    if not (env.get("OTEL_EXPORTER_OTLP_ENDPOINT") or env.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")):
        print("anyeval: set OTEL_EXPORTER_OTLP_ENDPOINT, or the trial root spans go nowhere", file=sys.stderr)
        return 2

    import yaml
    from harbor.models.job.config import JobConfig

    config = JobConfig.model_validate(yaml.safe_load(args.config.read_text()))
    try:
        ensure_eval_plain(config)
    except ImageError as error:
        print(f"anyeval: {error}", file=sys.stderr)
        return 2
    asyncio.run(run_job(config, _tracer_provider()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
