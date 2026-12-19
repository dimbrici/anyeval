"""Run a Harbor job with one trace per trial.

    OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:5000 \
    OTEL_EXPORTER_OTLP_HEADERS=x-mlflow-experiment-id=1 \
    python -m anyeval.run job.yaml --carrier pi-meter

job.yaml is a plain Harbor JobConfig (the same file `harbor run -c` takes). The
Harbor CLI cannot register trial hooks, so anyeval creates the job itself.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from anyeval.tracing.carrier import EnvCarrier, PiMeterCarrier, TraceCarrier
from anyeval.tracing.trial_trace import TrialTrace

CARRIERS: dict[str, Callable[[], TraceCarrier]] = {"pi-meter": PiMeterCarrier, "env": EnvCarrier}


def carrier_named(name: str) -> TraceCarrier:
    if name not in CARRIERS:
        raise ValueError(f"unknown carrier {name!r}; choose one of {', '.join(CARRIERS)}")
    return CARRIERS[name]()


async def _create_harbor_job(config: Any) -> Any:
    from harbor.job import Job

    return await Job.create(config)


async def run_job(
    config: Any,
    carrier: TraceCarrier,
    tracer_provider: Any,
    *,
    create_job: Callable[[Any], Awaitable[Any]] = _create_harbor_job,
) -> Any:
    job = await create_job(config)
    TrialTrace(tracer_provider.get_tracer("anyeval"), carrier).attach(job)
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
    parser.add_argument("--carrier", default="pi-meter", choices=sorted(CARRIERS))
    args = parser.parse_args(argv)

    if not (env.get("OTEL_EXPORTER_OTLP_ENDPOINT") or env.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")):
        print("anyeval: set OTEL_EXPORTER_OTLP_ENDPOINT, or the trial root spans go nowhere", file=sys.stderr)
        return 2

    import yaml
    from harbor.models.job.config import JobConfig

    config = JobConfig.model_validate(yaml.safe_load(args.config.read_text()))
    asyncio.run(run_job(config, carrier_named(args.carrier), _tracer_provider()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
