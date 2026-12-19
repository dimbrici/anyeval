import asyncio
import json
import shlex
from pathlib import Path

import pytest

pytest.importorskip("harbor")

from harbor.agents.installed.base import BaseInstalledAgent  # noqa: E402
from harbor.agents.installed.pi import Pi  # noqa: E402

from anyeval.agents import pi as traced  # noqa: E402
from anyeval.agents.pi import TracedPi  # noqa: E402

TP = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"


def make(tmp_path: Path, **options) -> TracedPi:
    logs = tmp_path / "t-1" / "agent"
    logs.mkdir(parents=True)
    return TracedPi(logs_dir=logs, model_name="openai/mock-model", version="1.8.0", skip_install=True, **options)


@pytest.fixture
def container(monkeypatch):
    """Records the commands run in the container and the order pi ran in; `fail` names commands that fail."""
    log: list[str] = []
    fail: set[str] = set()

    async def fake_exec(self, environment, command, env=None, cwd=None, timeout_sec=None):
        log.append(command)
        if any(word in command for word in fail):
            raise RuntimeError(f"failed: {command}")

    async def fake_pi_run(self, instruction, environment, context):
        log.append("<pi>")
        if "<pi>" in fail:
            raise RuntimeError("pi crashed")

    monkeypatch.setattr(BaseInstalledAgent, "_exec", fake_exec)
    monkeypatch.setattr(Pi, "run", fake_pi_run)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:5055")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", "x-mlflow-experiment-id=1")
    return log, fail


def settings_written(command: str) -> dict:
    """The JSON a settings command writes: the argument after printf '%s'."""
    words = shlex.split(command.split("&&", 1)[1])
    return json.loads(words[2])


def test_extra_extensions_become_pi_extension_flags(tmp_path):
    agent = make(tmp_path, extensions="/opt/pi-meter/extensions/meter.ts, /opt/bm/pi-extensions/index.ts")
    assert agent.build_cli_flags() == (
        "--extension /opt/pi-meter/extensions/meter.ts --extension /opt/bm/pi-extensions/index.ts"
    )


def test_extensions_also_accept_a_list(tmp_path):
    assert make(tmp_path, extensions=["/a.ts"]).build_cli_flags() == "--extension /a.ts"


def test_a_session_name_becomes_pi_s_name_flag(tmp_path):
    # bm's dispatch tools refuse to run unless the pi session is named "orchestrator".
    assert make(tmp_path, session_name="orchestrator").build_cli_flags() == "--name orchestrator"


def test_plain_pi_adds_no_flags(tmp_path):
    assert make(tmp_path).build_cli_flags() == ""


def test_in_an_open_trial_pi_meter_gets_its_settings_before_pi_and_a_flush_after(tmp_path, container, monkeypatch):
    log, _ = container
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: TP if logs_dir.parent.name == "t-1" else None)

    asyncio.run(make(tmp_path).run("do it", None, None))

    write, pi, flush = log
    assert write.startswith('mkdir -p "$HOME/.pi/agent" && printf')
    assert write.endswith('> "$HOME/.pi/agent/pi-meter.json"')
    assert settings_written(write) == {
        "PI_METER_SPANS_DIR": "/logs/agent/spans",
        "TRACEPARENT": TP,
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://host.docker.internal:5055",
        "OTEL_EXPORTER_OTLP_HEADERS": "x-mlflow-experiment-id=1",
    }
    assert pi == "<pi>"
    assert flush == "pi-meter flush"


def test_a_setup_command_runs_in_the_container_after_the_settings_and_before_pi(tmp_path, container, monkeypatch):
    log, _ = container
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: TP)
    asyncio.run(make(tmp_path, setup_command="herdr server &").run("do it", None, None))
    write, setup, pi, flush = log
    assert write.startswith("mkdir -p")
    assert (setup, pi, flush) == ("herdr server &", "<pi>", "pi-meter flush")


def test_a_setup_command_runs_without_a_trial_too(tmp_path, container, monkeypatch):
    log, _ = container
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: None)
    asyncio.run(make(tmp_path, setup_command="herdr server &").run("do it", None, None))
    assert log == ["herdr server &", "<pi>"]


def test_a_failing_setup_command_is_not_hidden(tmp_path, container, monkeypatch):
    # Unlike tracing, setup is part of the arm: pi must not run on a half-built container.
    log, fail = container
    fail.add("herdr")
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: None)
    with pytest.raises(RuntimeError, match="failed: herdr"):
        asyncio.run(make(tmp_path, setup_command="herdr server &").run("do it", None, None))
    assert "<pi>" not in log


def test_the_flush_command_can_be_changed(tmp_path, container, monkeypatch):
    log, _ = container
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: TP)
    asyncio.run(make(tmp_path, flush_command="npx --no-install pi-meter flush").run("do it", None, None))
    assert log[-1] == "npx --no-install pi-meter flush"


def test_flush_runs_even_when_pi_fails_and_pi_s_error_is_kept(tmp_path, container, monkeypatch):
    log, fail = container
    fail.add("<pi>")
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: TP)
    with pytest.raises(RuntimeError, match="pi crashed"):
        asyncio.run(make(tmp_path).run("do it", None, None))
    assert log[-1] == "pi-meter flush"


def test_tracing_trouble_never_changes_the_trial(tmp_path, container, monkeypatch, caplog):
    log, fail = container
    fail.update({"printf", "flush"})
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: TP)
    asyncio.run(make(tmp_path).run("do it", None, None))
    assert "<pi>" in log
    assert "pi-meter settings" in caplog.text and "pi-meter flush" in caplog.text


def test_outside_a_trial_pi_runs_alone(tmp_path, container, monkeypatch):
    log, _ = container
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: None)
    asyncio.run(make(tmp_path).run("do it", None, None))
    assert log == ["<pi>"]


def test_it_is_found_by_import_path():
    assert TracedPi.import_path() == "anyeval.agents.pi:TracedPi"
