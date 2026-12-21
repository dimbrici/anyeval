"""Readable names and totals for each trial in MLflow's trace list.

MLflow's list shows a trace's name and tags, not the attributes of its spans, so a run is
unreadable there without them. When the OTLP endpoint is MLflow, each trial gets:

- on start: its name (`<task> | <arm> | <model>`), task, arm, model and any extra labels
- on end: the verdict `anyeval.compare` gives it, and totals over all its sessions

Labels only describe a trial. If MLflow refuses one, the trial and its result are unchanged.
"""

from __future__ import annotations

import asyncio
import json
import logging
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from anyeval.tracing.trial_trace import traceparent_for
from anyeval.verdict import judge_trial

log = logging.getLogger(__name__)

EXPERIMENT_HEADER = "x-mlflow-experiment-id"
COST = "pi_meter.cost_usd"
LONG_COMMAND_S = 15

Request = Callable[..., dict[str, Any]]


class MlflowLabels:
    def __init__(
        self,
        experiment_id: str,
        request: Request,
        extra: Mapping[str, str],
        trace_id_for: Callable[[Any], str | None] | None = None,
    ):
        self.experiment_id = experiment_id
        self._request = request
        self._extra = dict(extra)
        self._trace_id_for = trace_id_for or _trace_id
        self._trace_ids: dict[Path, str] = {}

    @classmethod
    def from_env(cls, env: Mapping[str, str], extra: Mapping[str, str]) -> MlflowLabels | None:
        """Labels for the MLflow that `env` sends traces to, or None when it is not MLflow."""
        headers = env.get("OTEL_EXPORTER_OTLP_HEADERS", "")
        pairs = dict(pair.strip().split("=", 1) for pair in headers.split(",") if "=" in pair)
        experiment_id = pairs.get(EXPERIMENT_HEADER)
        endpoint = env.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        if not experiment_id or not endpoint:
            return None
        return cls(experiment_id, _http(endpoint.rstrip("/")), extra)

    async def on_start(self, event: Any) -> None:
        """Register after TrialTrace.on_start, which opens the trace."""
        trace_id = self._trace_id_for(event)
        if trace_id is None:
            return
        self._trace_ids[_trial_dir(event)] = f"tr-{trace_id}"
        await self._quietly(self._name, event)

    async def on_end(self, event: Any) -> None:
        if _trial_dir(event) in self._trace_ids:
            await self._quietly(self._finish, event)

    def _name(self, event: Any) -> None:
        # The trace is created here, before its first span, so a running trial has a name too.
        model = (event.config.agent.model_name or "").rsplit("/", 1)[-1]
        tags = {"task": event.task_name, "arm": _trial_dir(event).parent.name, "model": model, **self._extra}
        tags["mlflow.traceName"] = " | ".join((tags["task"], tags["arm"], tags["model"]))
        info = {
            "trace_id": self._trace_ids[_trial_dir(event)],
            "trace_location": {
                "type": "MLFLOW_EXPERIMENT",
                "mlflow_experiment": {"experiment_id": self.experiment_id},
            },
            "request_time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "state": "IN_PROGRESS",
            "tags": tags,
        }
        self._request("POST", "/api/3.0/mlflow/traces", {"trace": {"trace_info": info}})

    def _finish(self, event: Any) -> None:
        trace_id = self._trace_ids.pop(_trial_dir(event))
        found = self._request("GET", f"/api/3.0/mlflow/traces/get?trace_id={trace_id}&allow_partial=true")
        tags = {"verdict": judge_trial(_trial_dir(event)).verdict, **totals(found["trace"].get("spans", []))}
        for key, value in tags.items():
            self._request("PATCH", f"/api/3.0/mlflow/traces/{trace_id}/tags", {"key": key, "value": value})

    async def _quietly(self, step: Callable[[Any], None], event: Any) -> None:
        try:
            await asyncio.to_thread(step, event)
        except Exception as error:  # labels must never change the trial
            log.warning("anyeval: labelling %s in MLflow failed: %s", event.config.trial_name, error)


def totals(spans: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """What a trial used, over the spans of all its sessions."""
    cost, calls, errors, waiting = 0.0, 0, 0, 0.0
    for span in spans:
        name = span["name"]
        attributes = {a["key"]: next(iter(a["value"].values()), None) for a in span.get("attributes", [])}
        if name.startswith("chat"):
            calls += 1
            cost += float(attributes.get(COST) or 0)
        elif name.startswith("execute_tool"):
            errors += "error.type" in attributes
            seconds = _seconds(span)
            if name == "execute_tool bash" and seconds > LONG_COMMAND_S:
                waiting += seconds
    return {
        "cost_usd_all_agents": f"{cost:.4f}",
        "model_calls": str(calls),
        "tool_errors": str(errors),
        "waiting_s": f"{waiting:.0f}",
    }


def _seconds(span: Mapping[str, Any]) -> float:
    start, end = span.get("start_time_unix_nano"), span.get("end_time_unix_nano")
    return (int(end) - int(start)) / 1e9 if end is not None and start is not None else 0.0


def _trace_id(event: Any) -> str | None:
    traceparent = traceparent_for(_trial_dir(event) / "agent")
    return traceparent.split("-")[1] if traceparent else None


def _trial_dir(event: Any) -> Path:
    return Path(event.config.trials_dir) / event.config.trial_name


def _http(base_url: str) -> Request:
    def request(method: str, path: str, body: Any = None) -> dict[str, Any]:
        data = None if body is None else json.dumps(body).encode()
        call = urllib.request.Request(
            base_url + path, data, {"Content-Type": "application/json"}, method=method
        )
        with urllib.request.urlopen(call, timeout=30) as response:
            return json.loads(response.read() or b"{}")

    return request
