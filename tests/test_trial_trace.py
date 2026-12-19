import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from anyeval.tracing.trial_trace import AGENT_ENV_FILE, TrialTrace, read_agent_env


class RecordingCarrier:
    def __init__(self):
        self.prepared: list[tuple[Path, str]] = []
        self.finished: list[Path] = []

    def prepare(self, trial_dir: Path, traceparent: str) -> dict[str, str]:
        self.prepared.append((trial_dir, traceparent))
        return {"TRACEPARENT": traceparent}

    def finish(self, trial_dir: Path) -> bool:
        self.finished.append(trial_dir)
        return True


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


def test_start_opens_the_root_span_and_hands_its_traceparent_to_the_carrier(tmp_path, spans):
    exporter, tracer = spans
    carrier = RecordingCarrier()
    trace = TrialTrace(tracer, carrier)

    run(trace.on_start(event(tmp_path)))

    trial_dir, traceparent = carrier.prepared[0]
    assert trial_dir == tmp_path / "t-1"
    version, trace_id, span_id, flags = traceparent.split("-")
    assert version == "00"
    assert int(flags, 16) & 1  # sampled
    assert len(trace_id) == 32 and len(span_id) == 16
    assert exporter.get_finished_spans() == ()  # still open while the agent runs


def test_start_leaves_the_agent_env_in_the_mounted_agent_folder(tmp_path, spans):
    _, tracer = spans
    trace = TrialTrace(tracer, RecordingCarrier())

    run(trace.on_start(event(tmp_path)))

    agent_dir = tmp_path / "t-1" / "agent"
    env = json.loads((agent_dir / AGENT_ENV_FILE).read_text())
    assert set(env) == {"TRACEPARENT"}
    assert read_agent_env(agent_dir) == env


def test_read_agent_env_is_empty_when_no_trace_was_opened(tmp_path):
    assert read_agent_env(tmp_path) == {}


def test_end_puts_the_reward_on_the_root_span_then_flushes(tmp_path, spans):
    exporter, tracer = spans
    carrier = RecordingCarrier()
    trace = TrialTrace(tracer, carrier)

    run(trace.on_start(event(tmp_path)))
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
    assert carrier.finished == [tmp_path / "t-1"]

    traceparent = carrier.prepared[0][1]
    assert traceparent.split("-")[1] == format(root.context.trace_id, "032x")
    assert traceparent.split("-")[2] == format(root.context.span_id, "016x")


def test_a_failed_trial_ends_with_an_error_status_and_no_reward(tmp_path, spans):
    exporter, tracer = spans
    trace = TrialTrace(tracer, RecordingCarrier())
    failure = SimpleNamespace(exception_type="AgentTimeoutError", exception_message="took too long")

    run(trace.on_start(event(tmp_path)))
    run(trace.on_end(event(tmp_path, exception=failure)))

    (root,) = exporter.get_finished_spans()
    assert root.status.status_code == StatusCode.ERROR
    assert "AgentTimeoutError" in root.status.description
    assert not any(key.startswith("anyeval.reward.") for key in root.attributes)


def test_each_trial_gets_its_own_trace(tmp_path, spans):
    exporter, tracer = spans
    carrier = RecordingCarrier()
    trace = TrialTrace(tracer, carrier)

    run(trace.on_start(event(tmp_path, name="a")))
    run(trace.on_start(event(tmp_path, name="b")))
    run(trace.on_end(event(tmp_path, name="b", rewards={"reward": 0})))
    run(trace.on_end(event(tmp_path, name="a", rewards={"reward": 1})))

    by_trial = {s.attributes["anyeval.trial"]: s for s in exporter.get_finished_spans()}
    assert by_trial["a"].context.trace_id != by_trial["b"].context.trace_id
    assert by_trial["a"].attributes["anyeval.reward.reward"] == 1


def test_end_without_start_does_nothing(tmp_path, spans):
    exporter, tracer = spans
    carrier = RecordingCarrier()

    run(TrialTrace(tracer, carrier).on_end(event(tmp_path)))

    assert exporter.get_finished_spans() == ()
    assert carrier.finished == []


def test_attach_registers_start_and_end_hooks_on_a_harbor_job(spans):
    _, tracer = spans
    trace = TrialTrace(tracer, RecordingCarrier())
    job = SimpleNamespace(started=[], ended=[])
    job.on_trial_started = lambda cb: job.started.append(cb) or job
    job.on_trial_ended = lambda cb: job.ended.append(cb) or job

    assert trace.attach(job) is job
    assert job.started == [trace.on_start]
    assert job.ended == [trace.on_end]


def test_a_carrier_that_fails_at_start_closes_the_root_span_as_an_error(tmp_path, spans):
    exporter, tracer = spans

    class Broken(RecordingCarrier):
        def prepare(self, trial_dir, traceparent):
            raise RuntimeError("pi-meter not installed")

    trace = TrialTrace(tracer, Broken())
    with pytest.raises(RuntimeError):
        run(trace.on_start(event(tmp_path)))

    (root,) = exporter.get_finished_spans()
    assert root.status.status_code == StatusCode.ERROR
    run(trace.on_end(event(tmp_path)))  # nothing left open
    assert len(exporter.get_finished_spans()) == 1
