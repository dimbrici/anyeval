import asyncio
from types import SimpleNamespace

import pytest

from anyeval import run as runner


class FakeJob:
    def __init__(self):
        self.started, self.ended = [], []

    def on_trial_started(self, cb):
        self.started.append(cb)
        return self

    def on_trial_ended(self, cb):
        self.ended.append(cb)
        return self

    async def run(self):
        return "job-result"


class FakeProvider:
    def __init__(self):
        self.flushed = 0

    def get_tracer(self, name):
        return SimpleNamespace(name=name)

    def force_flush(self):
        self.flushed += 1


def test_run_job_traces_every_trial_and_flushes_at_the_end():
    job, provider = FakeJob(), FakeProvider()

    async def create(config):
        assert config == "cfg"
        return job

    result = asyncio.run(runner.run_job("cfg", provider, create_job=create))

    assert result == "job-result"
    assert len(job.started) == 1 and len(job.ended) == 1
    assert provider.flushed == 1


def test_main_refuses_to_run_without_an_otlp_endpoint(tmp_path, capsys):
    config = tmp_path / "job.yaml"
    config.write_text("jobs_dir: jobs\n")
    assert runner.main([str(config)], env={}) == 2
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" in capsys.readouterr().err


def test_run_job_labels_every_trial_after_opening_its_trace():
    job = FakeJob()
    labels = SimpleNamespace(on_start=object(), on_end=object())

    async def create(config):
        return job

    asyncio.run(runner.run_job("cfg", FakeProvider(), create_job=create, labels=labels))

    assert job.started[-1] is labels.on_start and len(job.started) == 2
    assert job.ended[-1] is labels.on_end and len(job.ended) == 2


def test_labels_are_read_as_key_value_pairs():
    assert runner.parse_labels(["arm=harness", "note=a=b"]) == {"arm": "harness", "note": "a=b"}
    with pytest.raises(ValueError):
        runner.parse_labels(["arm"])
