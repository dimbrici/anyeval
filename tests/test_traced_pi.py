import asyncio
import json
from pathlib import Path

import pytest

pytest.importorskip("harbor")

from harbor.agents.installed.base import BaseInstalledAgent  # noqa: E402

from anyeval.agents.pi import TracedPi  # noqa: E402
from anyeval.tracing.trial_trace import AGENT_ENV_FILE  # noqa: E402


def make(tmp_path: Path, **options) -> TracedPi:
    return TracedPi(logs_dir=tmp_path, model_name="openai/mock-model", version="1.8.0", skip_install=True, **options)


def test_extra_extensions_become_pi_extension_flags(tmp_path):
    agent = make(tmp_path, extensions="/opt/pi-meter/extensions/meter.ts, /opt/bm/pi-extensions/index.ts")
    assert agent.build_cli_flags() == (
        "--extension /opt/pi-meter/extensions/meter.ts --extension /opt/bm/pi-extensions/index.ts"
    )


def test_extensions_also_accept_a_list(tmp_path):
    agent = make(tmp_path, extensions=["/a.ts"])
    assert agent.build_cli_flags() == "--extension /a.ts"


def test_plain_pi_adds_no_flags(tmp_path):
    assert make(tmp_path).build_cli_flags() == ""


def test_pi_gets_the_trial_trace_env(tmp_path, monkeypatch):
    (tmp_path / AGENT_ENV_FILE).write_text(json.dumps({"PI_METER_SPANS_DIR": "/logs/agent/spans"}))
    seen = {}

    async def fake_exec(self, environment, command, env=None, cwd=None, timeout_sec=None):
        seen["env"] = env

    monkeypatch.setattr(BaseInstalledAgent, "_exec", fake_exec)
    asyncio.run(make(tmp_path).exec_as_agent(None, "pi --print", env={"OPENAI_API_KEY": "dummy"}))

    assert seen["env"] == {"OPENAI_API_KEY": "dummy", "PI_METER_SPANS_DIR": "/logs/agent/spans"}


def test_without_a_trial_trace_the_env_is_unchanged(tmp_path, monkeypatch):
    seen = {}

    async def fake_exec(self, environment, command, env=None, cwd=None, timeout_sec=None):
        seen["env"] = env

    monkeypatch.setattr(BaseInstalledAgent, "_exec", fake_exec)
    asyncio.run(make(tmp_path).exec_as_agent(None, "true"))

    assert seen["env"] is None


def test_it_is_found_by_import_path():
    assert TracedPi.import_path() == "anyeval.agents.pi:TracedPi"
