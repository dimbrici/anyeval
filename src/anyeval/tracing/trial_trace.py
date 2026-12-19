"""One trace per Harbor trial, with the trial's reward on its root span.

Harbor owns the trial lifecycle, so the root span follows Harbor's trial hooks:
it opens on START, before the agent environment exists, and ends on END, after
the verifier has written the reward and the container has stopped. The carrier
delivers the root span's traceparent to the agent sessions in between.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode, Tracer
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from .carrier import TraceCarrier

AGENT_ENV_FILE = "anyeval-env.json"
"""Written into the trial's agent log folder; agent adapters export it before the agent runs."""

_propagator = TraceContextTextMapPropagator()


def read_agent_env(agent_logs_dir: Path) -> dict[str, str]:
    """The environment a trial's carrier asked for, or {} when no trace was opened."""
    path = Path(agent_logs_dir) / AGENT_ENV_FILE
    if not path.exists():
        return {}
    return json.loads(path.read_text())


class TrialTrace:
    def __init__(self, tracer: Tracer, carrier: TraceCarrier):
        self._tracer = tracer
        self._carrier = carrier
        self._open: dict[Path, Span] = {}

    def attach(self, job: Any) -> Any:
        """Register on a harbor.job.Job; returns the job."""
        job.on_trial_started(self.on_start)
        job.on_trial_ended(self.on_end)
        return job

    async def on_start(self, event: Any) -> None:
        trial_dir = _trial_dir(event)
        agent = event.config.agent
        span = self._tracer.start_span(
            f"trial {event.task_name}",
            context=trace.set_span_in_context(trace.INVALID_SPAN),  # always a new trace
            attributes=_without_none(
                {
                    "anyeval.task": event.task_name,
                    "anyeval.trial": event.config.trial_name,
                    "anyeval.agent": agent.name or agent.import_path,
                    "anyeval.model": agent.model_name,
                }
            ),
        )
        headers: dict[str, str] = {}
        _propagator.inject(headers, context=trace.set_span_in_context(span))
        try:
            env = self._carrier.prepare(trial_dir, headers["traceparent"])
        except Exception as error:
            span.set_status(Status(StatusCode.ERROR, f"carrier: {error}"))
            span.end()
            raise
        self._open[trial_dir] = span
        agent_dir = trial_dir / "agent"
        agent_dir.mkdir(parents=True, exist_ok=True)
        (agent_dir / AGENT_ENV_FILE).write_text(json.dumps(env, indent=2) + "\n")

    async def on_end(self, event: Any) -> None:
        trial_dir = _trial_dir(event)
        span = self._open.pop(trial_dir, None)
        if span is None:
            return
        result = event.result
        failure = result.exception_info
        if failure is not None:
            span.set_status(Status(StatusCode.ERROR, f"{failure.exception_type}: {failure.exception_message}"))
        elif result.verifier_result is not None:
            for key, value in (result.verifier_result.rewards or {}).items():
                span.set_attribute(f"anyeval.reward.{key}", value)
        span.end()
        self._carrier.finish(trial_dir)


def _trial_dir(event: Any) -> Path:
    return Path(event.config.trials_dir) / event.config.trial_name


def _without_none(attributes: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in attributes.items() if value is not None}
