import subprocess
from pathlib import Path

import pytest

from anyeval.tracing.carrier import (
    EnvCarrier,
    PiMeterCarrier,
    TrialAlreadyOpen,
)

TP = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"


class FakeRun:
    """Stands in for subprocess.run and records each command."""

    def __init__(self, *codes: int):
        self.codes = list(codes)
        self.calls: list[list[str]] = []

    def __call__(self, args, **kwargs):
        self.calls.append(list(args))
        code = self.codes.pop(0) if self.codes else 0
        return subprocess.CompletedProcess(args, code, stdout="", stderr="boom")


def test_env_carrier_hands_the_traceparent_to_the_agent(tmp_path: Path):
    carrier = EnvCarrier()
    assert carrier.prepare(tmp_path, TP) == {"TRACEPARENT": TP}
    assert carrier.finish(tmp_path) is True


def test_pi_meter_carrier_opens_the_trial_in_the_mounted_agent_folder(tmp_path: Path):
    run = FakeRun(0)
    carrier = PiMeterCarrier(run=run)

    env = carrier.prepare(tmp_path, TP)

    spans_dir = tmp_path / "agent" / "spans"
    assert run.calls == [["npx", "--no-install", "pi-meter", "trial", "open", str(spans_dir), TP]]
    assert env == {"PI_METER_SPANS_DIR": "/logs/agent/spans"}


def test_pi_meter_carrier_refuses_a_folder_that_already_holds_a_trial(tmp_path: Path):
    carrier = PiMeterCarrier(run=FakeRun(1))
    with pytest.raises(TrialAlreadyOpen):
        carrier.prepare(tmp_path, TP)


def test_pi_meter_carrier_reports_misuse(tmp_path: Path):
    carrier = PiMeterCarrier(run=FakeRun(2))
    with pytest.raises(RuntimeError, match="boom"):
        carrier.prepare(tmp_path, TP)


def test_pi_meter_carrier_flushes_saved_spans_at_the_end(tmp_path: Path):
    run = FakeRun(0)
    carrier = PiMeterCarrier(run=run, command=("pi-meter",))

    assert carrier.finish(tmp_path) is True
    assert run.calls == [["pi-meter", "flush", str(tmp_path / "agent" / "spans")]]


def test_pi_meter_carrier_says_when_spans_were_kept_for_later(tmp_path: Path):
    assert PiMeterCarrier(run=FakeRun(1)).finish(tmp_path) is False


def test_pi_meter_carrier_raises_when_flush_is_misused(tmp_path: Path):
    with pytest.raises(RuntimeError):
        PiMeterCarrier(run=FakeRun(2)).finish(tmp_path)
