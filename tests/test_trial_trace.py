import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from anyeval.tracing.trial_trace import TrialTrace, traceparent_for


def event(tmp_path: Path, *, rewards=None, exception=None, name="t-1"):
    """The parts of Harbor's TrialHookEvent that TrialTrace reads."""
    verifier = SimpleNamespace(rewards=rewards) if rewards is not None else None
    return SimpleNamespace(
        task_name="refactor-pricing",
        config=SimpleNamespace(
            trials_dir=tmp_path,
            trial_name=name,
            agent=SimpleNamespace(name="pi", import_path=None, model_name="commandcode/deepseek-v4.1-flash"),
        ),
        result=SimpleNamespace(verifier_result=verifier, exception_info=exception),
    )


@pytest.fixture
def spans():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return exporter, provider.get_tracer("anyeval")


def run(coro):
    return asyncio.run(coro)


def test_start_opens_the_root_span_and_its_agent_can_ask_for_the_traceparent(tmp_path, spans):
    exporter, tracer = spans
    trace = TrialTrace(tracer)

    run(trace.on_start(event(tmp_path)))

    traceparent = traceparent_for(tmp_path / "t-1" / "agent")
    version, trace_id, span_id, flags = traceparent.split("-")
    assert version == "00"
    assert int(flags, 16) & 1  # sampled
    assert len(trace_id) == 32 and len(span_id) == 16
    assert exporter.get_finished_spans() == ()  # still open while the agent runs
    run(trace.on_end(event(tmp_path)))


def test_no_traceparent_for_an_agent_without_an_open_trial(tmp_path):
    assert traceparent_for(tmp_path / "nope" / "agent") is None


def test_end_puts_the_reward_on_the_root_span(tmp_path, spans):
    exporter, tracer = spans
    trace = TrialTrace(tracer)

    run(trace.on_start(event(tmp_path)))
    traceparent = traceparent_for(tmp_path / "t-1" / "agent")
    run(trace.on_end(event(tmp_path, rewards={"reward": 1.0, "hidden_tests": 0.75})))

    (root,) = exporter.get_finished_spans()
    assert root.parent is None
    assert root.name == "trial refactor-pricing"
    assert root.attributes["anyeval.task"] == "refactor-pricing"
    assert root.attributes["anyeval.trial"] == "t-1"
    assert root.attributes["anyeval.agent"] == "pi"
    assert root.attributes["anyeval.model"] == "commandcode/deepseek-v4.1-flash"
    assert root.attributes["anyeval.reward.reward"] == 1.0
    assert root.attributes["anyeval.reward.hidden_tests"] == 0.75
    assert root.status.status_code == StatusCode.UNSET
    assert traceparent.split("-")[1] == format(root.context.trace_id, "032x")
    assert traceparent.split("-")[2] == format(root.context.span_id, "016x")
    assert traceparent_for(tmp_path / "t-1" / "agent") is None


def test_a_failed_trial_ends_with_an_error_status(tmp_path, spans):
    exporter, tracer = spans
    trace = TrialTrace(tracer)
    failure = SimpleNamespace(exception_type="AgentTimeoutError", exception_message="took too long")

    run(trace.on_start(event(tmp_path)))
    run(trace.on_end(event(tmp_path, exception=failure)))

    (root,) = exporter.get_finished_spans()
    assert root.status.status_code == StatusCode.ERROR
    assert "AgentTimeoutError" in root.status.description
    assert not any(key.startswith("anyeval.reward.") for key in root.attributes)


def test_a_failed_trial_that_was_still_graded_keeps_its_reward(tmp_path, spans):
    exporter, tracer = spans
    trace = TrialTrace(tracer)
    failure = SimpleNamespace(exception_type="AgentTimeoutError", exception_message="took too long")

    run(trace.on_start(event(tmp_path)))
    run(trace.on_end(event(tmp_path, rewards={"reward": 0.0}, exception=failure)))

    (root,) = exporter.get_finished_spans()
    assert root.status.status_code == StatusCode.ERROR
    assert root.attributes["anyeval.reward.reward"] == 0.0


def test_each_trial_gets_its_own_trace(tmp_path, spans):
    exporter, tracer = spans
    trace = TrialTrace(tracer)

    run(trace.on_start(event(tmp_path, name="a")))
    run(trace.on_start(event(tmp_path, name="b")))
    assert traceparent_for(tmp_path / "a" / "agent") != traceparent_for(tmp_path / "b" / "agent")
    run(trace.on_end(event(tmp_path, name="b", rewards={"reward": 0})))
    run(trace.on_end(event(tmp_path, name="a", rewards={"reward": 1})))

    by_trial = {s.attributes["anyeval.trial"]: s for s in exporter.get_finished_spans()}
    assert by_trial["a"].context.trace_id != by_trial["b"].context.trace_id
    assert by_trial["a"].attributes["anyeval.reward.reward"] == 1


def test_end_without_start_does_nothing(tmp_path, spans):
    exporter, tracer = spans
    run(TrialTrace(tracer).on_end(event(tmp_path)))
    assert exporter.get_finished_spans() == ()


def test_attach_registers_start_and_end_hooks_on_a_harbor_job(spans):
    _, tracer = spans
    trace = TrialTrace(tracer)
    job = SimpleNamespace(started=[], ended=[])
    job.on_trial_started = lambda cb: job.started.append(cb) or job
    job.on_trial_ended = lambda cb: job.ended.append(cb) or job

    assert trace.attach(job) is job
    assert job.started == [trace.on_start]
    assert job.ended == [trace.on_end]


def graded(tmp_path: Path, reward: float, name="t-1") -> None:
    """The files Harbor has written by the time it reports END, for an agent that stopped by itself."""
    trial = tmp_path / name
    (trial / "agent").mkdir(parents=True)
    (trial / "agent" / "pi.txt").write_text('{"type": "agent_settled"}\n')
    result = {"reward_valid": True, "verifier_result": {"rewards": {"reward": reward}}}
    (trial / "result.json").write_text(json.dumps(result))


@pytest.mark.parametrize(("reward", "verdict"), [(1, "pass"), (0, "fail")])
def test_end_puts_the_verdict_and_readable_columns_on_the_root_span(tmp_path, spans, reward, verdict):
    exporter, tracer = spans
    trace = TrialTrace(tracer)
    graded(tmp_path, reward)

    run(trace.on_start(event(tmp_path)))
    run(trace.on_end(event(tmp_path, rewards={"reward": reward})))

    (root,) = exporter.get_finished_spans()
    assert root.attributes["anyeval.verdict"] == verdict
    assert root.attributes["mlflow.traceTag.verdict"] == verdict
    assert root.attributes["mlflow.traceTag.task"] == "refactor-pricing"
    assert root.attributes["mlflow.traceTag.model"] == "deepseek-v4.1-flash"
    name = f"refactor-pricing | {tmp_path.name} | deepseek-v4.1-flash"
    assert root.attributes["mlflow.traceTag.mlflow.traceName"] == name


def test_a_trial_that_cannot_be_judged_still_closes_its_trace(tmp_path, spans, caplog):
    exporter, tracer = spans
    trace = TrialTrace(tracer)

    run(trace.on_start(event(tmp_path)))  # no result.json on disk
    run(trace.on_end(event(tmp_path)))

    (root,) = exporter.get_finished_spans()
    assert "anyeval.verdict" not in root.attributes
    assert root.attributes["mlflow.traceTag.task"] == "refactor-pricing"
    assert "no verdict for t-1" in caplog.text
