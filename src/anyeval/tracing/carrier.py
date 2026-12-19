"""How a trial's trace identity reaches the agent sessions inside it.

anyeval's core knows only a W3C traceparent. A carrier is the port that delivers it:
`prepare` runs before the agent starts and returns the environment variables the
agent needs, `finish` runs after the agent and its container have stopped.
Each tool the agent may run with gets its own adapter.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol


class TraceCarrier(Protocol):
    def prepare(self, trial_dir: Path, traceparent: str) -> dict[str, str]: ...

    def finish(self, trial_dir: Path) -> bool: ...


class TrialAlreadyOpen(RuntimeError):
    """The trial's spans folder already names another trace."""


class EnvCarrier:
    """The standard OTel carrier: the agent inherits TRACEPARENT."""

    def prepare(self, trial_dir: Path, traceparent: str) -> dict[str, str]:
        return {"TRACEPARENT": traceparent}

    def finish(self, trial_dir: Path) -> bool:
        return True


Run = Callable[..., subprocess.CompletedProcess]


class PiMeterCarrier:
    """Adapter for agents metered by pi-meter, through its runner interface.

    The spans folder lives in Harbor's agent log folder: `trial_dir/agent/` on the
    host is mounted at `/logs/agent` in the container, so the runner writes the
    trace-context file before pi starts, and reads pi-meter's saved spans after.
    Exit codes follow pi-meter's CLI: 0 ok, 1 refused or kept, 2 misuse.
    """

    def __init__(
        self,
        *,
        command: Sequence[str] = ("npx", "--no-install", "pi-meter"),
        spans_subdir: str = "spans",
        container_agent_dir: str = "/logs/agent",
        run: Run = subprocess.run,
    ):
        self._command = list(command)
        self._spans_subdir = spans_subdir
        self._container_agent_dir = container_agent_dir.rstrip("/")
        self._run = run

    def spans_dir(self, trial_dir: Path) -> Path:
        return trial_dir / "agent" / self._spans_subdir

    def prepare(self, trial_dir: Path, traceparent: str) -> dict[str, str]:
        spans_dir = self.spans_dir(trial_dir)
        done = self._pi_meter("trial", "open", str(spans_dir), traceparent)
        if done.returncode == 1:
            raise TrialAlreadyOpen(f"{spans_dir} already holds a trial: {done.stderr.strip()}")
        return {"PI_METER_SPANS_DIR": f"{self._container_agent_dir}/{self._spans_subdir}"}

    def finish(self, trial_dir: Path) -> bool:
        """Resend spans pi-meter saved to disk. False when some are kept for later."""
        return self._pi_meter("flush", str(self.spans_dir(trial_dir))).returncode == 0

    def _pi_meter(self, *args: str) -> subprocess.CompletedProcess:
        done = self._run([*self._command, *args], capture_output=True, text=True, check=False)
        if done.returncode not in (0, 1):
            raise RuntimeError(f"pi-meter {' '.join(args[:2])} failed: {done.stderr.strip()}")
        return done
