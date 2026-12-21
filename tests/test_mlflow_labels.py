import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace

from anyeval.tracing.mlflow_labels import MlflowLabels, totals

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"


class FakeMlflow:
    """Records each call; answers the trace read with `spans`."""

    def __init__(self, spans=(), error=None):
        self.calls, self.spans, self.error = [], list(spans), error

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.error:
            raise self.error
        return {"trace": {"spans": self.spans}} if method == "GET" else {}

    def tags(self):
        return {body["key"]: body["value"] for method, _, body in self.calls if method == "PATCH"}


def span(name, seconds=1.0, **attributes):
    def value(v):
        if isinstance(v, float):
            return {"double_value": v}
        return {"string_value": v}

    return {
        "name": name,
        "start_time_unix_nano": 0,
        "end_time_unix_nano": int(seconds * 1e9),
        "attributes": [{"key": k.replace("__", "."), "value": value(v)} for k, v in attributes.items()],
    }


FIXTURES = Path(__file__).parent / "fixtures" / "verdict"


def event(trials_dir: Path, *, trial_name="t-1"):
    return SimpleNamespace(
        task_name="H1-rate-limiter",
        config=SimpleNamespace(
            trials_dir=trials_dir,
            trial_name=trial_name,
            agent=SimpleNamespace(model_name="commandcode/z-ai/glm-5.3-flash"),
        ),
    )


def labels(mlflow, **extra):
    return MlflowLabels("2", mlflow, extra, trace_id_for=lambda _event: TRACE_ID)


def test_a_run_has_its_name_in_mlflow_as_soon_as_it_starts(tmp_path):
    mlflow = FakeMlflow()

    asyncio.run(labels(mlflow, harness_version="36ff74b").on_start(event(tmp_path / "bm-glm")))

    ((method, path, body),) = mlflow.calls
    info = body["trace"]["trace_info"]
    assert (method, path) == ("POST", "/api/3.0/mlflow/traces")
    assert info["trace_id"] == f"tr-{TRACE_ID}"
    assert info["trace_location"]["mlflow_experiment"]["experiment_id"] == "2"
    assert info["tags"] == {
        "mlflow.traceName": "H1-rate-limiter | bm-glm | glm-5.3-flash",
        "task": "H1-rate-limiter",
        "arm": "bm-glm",
        "model": "glm-5.3-flash",
        "harness_version": "36ff74b",
    }


def test_the_arm_can_be_named_instead_of_taken_from_the_job_folder(tmp_path):
    mlflow = FakeMlflow()

    asyncio.run(labels(mlflow, arm="harness").on_start(event(tmp_path)))

    tags = mlflow.calls[0][2]["trace"]["trace_info"]["tags"]
    assert tags["arm"] == "harness"
    assert tags["mlflow.traceName"] == "H1-rate-limiter | harness | glm-5.3-flash"


def test_the_end_adds_the_verdict_and_the_totals_of_every_session():
    mlflow = FakeMlflow([span("chat glm", pi_meter__cost_usd=0.25), span("chat glm", pi_meter__cost_usd=0.5)])
    run, trial = labels(mlflow), event(FIXTURES, trial_name="pass-mock")

    asyncio.run(run.on_start(trial))
    asyncio.run(run.on_end(trial))

    tags = mlflow.tags()
    assert tags["verdict"] == "pass"
    assert tags["cost_usd_all_agents"] == "0.7500"
    assert tags["model_calls"] == "2"


def test_a_run_that_timed_out_is_not_run_as_in_compare():
    mlflow = FakeMlflow()
    run, trial = labels(mlflow), event(FIXTURES, trial_name="agent-timeout")

    asyncio.run(run.on_start(trial))
    asyncio.run(run.on_end(trial))

    assert mlflow.tags()["verdict"] == "not-run"


def test_totals_count_calls_errors_and_long_shell_commands():
    spans = [
        span("trial x", 900),
        span("chat glm", 3, pi_meter__cost_usd=0.1),
        span("execute_tool orch_dispatch", 1, error__type="tool_error"),
        span("execute_tool bash", 60),
        span("execute_tool bash", 2),
    ]

    assert totals(spans) == {
        "cost_usd_all_agents": "0.1000",
        "model_calls": "1",
        "tool_errors": "1",
        "waiting_s": "60",
    }


def test_a_span_without_an_end_does_not_break_the_totals():
    open_span = span("execute_tool bash", 60)
    open_span["end_time_unix_nano"] = None
    assert totals([open_span])["waiting_s"] == "0"


def test_an_unreachable_mlflow_only_logs_a_warning(caplog):
    run, trial = labels(FakeMlflow(error=OSError("refused"))), event(FIXTURES, trial_name="pass-mock")

    with caplog.at_level(logging.WARNING):
        asyncio.run(run.on_start(trial))
        asyncio.run(run.on_end(trial))

    assert caplog.text.count("refused") == 2


def test_labels_are_only_used_when_the_endpoint_is_mlflow():
    plain = {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:4318"}
    mlflow = {
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:5000/",
        "OTEL_EXPORTER_OTLP_HEADERS": "x-other=1,x-mlflow-experiment-id=7",
    }

    assert MlflowLabels.from_env(plain, {}) is None
    assert MlflowLabels.from_env(mlflow, {}).experiment_id == "7"
