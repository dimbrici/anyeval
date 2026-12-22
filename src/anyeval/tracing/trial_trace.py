"""One trace per Harbor trial, with the trial's reward and verdict on its root span.

Harbor owns the trial lifecycle, so the root span follows Harbor's trial hooks: it opens on
START, before the agent environment exists, and ends on END, after the verifier has written
the reward and the container has stopped. In between, the trial's agent adapter asks for the
root span's traceparent with `traceparent_for` and hands it to the agent however that agent
takes it. Harbor runs hooks and agents in one process, so nothing is written to disk for it.

anyeval sends only what it knows: which trial this is and how it was graded. What the agent
used (cost, calls, waiting) is measured and sent by the agent's own meter.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode, Tracer
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from anyeval.verdict import judge_trial

log = logging.getLogger(__name__)

MLFLOW_COLUMN = "mlflow.traceTag."
"""On a root span, MLflow shows `mlflow.traceTag.<name>` as a column of its trace list."""

_propagator = TraceContextTextMapPropagator()
_open: dict[Path, Span] = {}


def traceparent_for(agent_logs_dir: Path) -> str | None:
    """The W3C traceparent of the trial that owns `agent_logs_dir` (`<trial dir>/agent`), if one is open."""
    span = _open.get(Path(agent_logs_dir).parent)
    if span is None:
        return None
    headers: dict[str, str] = {}
    _propagator.inject(headers, context=trace.set_span_in_context(span))
    return headers["traceparent"]


class TrialTrace:
    def __init__(self, tracer: Tracer):
        self._tracer = tracer

    def attach(self, job: Any) -> Any:
        """Register on a harbor.job.Job; returns the job."""
        job.on_trial_started(self.on_start)
        job.on_trial_ended(self.on_end)
        return job

    async def on_start(self, event: Any) -> None:
        agent = event.config.agent
        _open[_trial_dir(event)] = self._tracer.start_span(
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

    async def on_end(self, event: Any) -> None:
        span = _open.pop(_trial_dir(event), None)
        if span is None:
            return
        result = event.result
        if result.verifier_result is not None:
            for key, value in (result.verifier_result.rewards or {}).items():
                span.set_attribute(f"anyeval.reward.{key}", value)
        span.set_attributes(_description(event))
        failure = result.exception_info
        if failure is not None:
            span.set_status(Status(StatusCode.ERROR, f"{failure.exception_type}: {failure.exception_message}"))
        span.end()


def _description(event: Any) -> dict[str, str]:
    """The verdict, and the columns that make the trial readable in MLflow's trace list."""
    model = (event.config.agent.model_name or "").rsplit("/", 1)[-1]
    job = Path(event.config.trials_dir).name
    columns = {
        "task": event.task_name,
        "model": model,
        "mlflow.traceName": f"{event.task_name} | {job} | {model}",
    }
    verdict = _verdict(event)
    if verdict is not None:
        columns["verdict"] = verdict
    described = {MLFLOW_COLUMN + name: value for name, value in columns.items()}
    return described if verdict is None else {"anyeval.verdict": verdict, **described}


def _verdict(event: Any) -> str | None:
    """The verdict `anyeval.compare` gives; Harbor has written the trial's files by END."""
    try:
        return judge_trial(_trial_dir(event)).verdict
    except Exception as error:  # tracing must never change the trial
        log.warning("anyeval: no verdict for %s: %s", event.config.trial_name, error)
        return None


def _trial_dir(event: Any) -> Path:
    return Path(event.config.trials_dir) / event.config.trial_name


def _without_none(attributes: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in attributes.items() if value is not None}
