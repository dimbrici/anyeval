"""Harbor's pi agent, plus the two things an eval arm needs on top of it.

1. Extra pi extensions per arm (`--ak extensions=...`): plain pi has none, the
   bm arms list bm's extensions, a metered arm adds pi-meter's. The image must
   already contain them; this only tells pi where they are.
2. The trial's trace: whatever environment the trial's carrier asked for
   (see anyeval.tracing.trial_trace) is added to every command pi runs with.

The adapter knows neither pi-meter nor bm by name.
"""

from __future__ import annotations

import shlex
from typing import Any

from harbor.agents.installed.pi import Pi, PiOptions
from pydantic import Field, field_validator

from anyeval.tracing.trial_trace import read_agent_env


class TracedPiOptions(PiOptions):
    extensions: list[str] = Field(
        default_factory=list,
        description="Extra pi extensions (paths in the container), comma-separated or a list.",
    )

    @field_validator("extensions", mode="before")
    @classmethod
    def _split(cls, value: Any) -> Any:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


class TracedPi(Pi):
    options_model = TracedPiOptions
    options: TracedPiOptions

    @staticmethod
    def name() -> str:
        return "traced-pi"

    def build_cli_flags(self) -> str:
        flags = [super().build_cli_flags()]
        flags += [f"--extension {shlex.quote(path)}" for path in self.options.extensions]
        return " ".join(flag for flag in flags if flag)

    async def exec_as_agent(self, environment, command, env=None, cwd=None, timeout_sec=None):
        trace_env = read_agent_env(self.logs_dir)
        if trace_env:
            env = {**(env or {}), **trace_env}
        return await super().exec_as_agent(environment, command, env=env, cwd=cwd, timeout_sec=timeout_sec)
