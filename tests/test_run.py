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


def test_main_stops_before_the_job_when_a_needed_image_cannot_be_built(tmp_path, capsys, monkeypatch):
    pytest.importorskip("harbor")

    def fail(config):
        raise runner.ImageError("docker build failed")

    monkeypatch.setattr(runner, "ensure_eval_plain", fail)
    monkeypatch.setattr(runner, "run_job", lambda *a, **kw: pytest.fail("the job must not start"))
    config = tmp_path / "job.yaml"
    config.write_text("jobs_dir: jobs\n")
    assert runner.main([str(config)], env={"OTEL_EXPORTER_OTLP_ENDPOINT": "http://x"}) == 2
    assert "docker build failed" in capsys.readouterr().err
