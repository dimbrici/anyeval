"""Harbor's pi agent, plus the three things an eval arm needs on top of it.

1. Extra pi extensions per arm (`--ak extensions=...`): plain pi has none, the bm arms list
   bm's extensions, a metered arm adds pi-meter's. The image must already contain them; this
   only tells pi where they are.
2. Setup the arm needs before pi starts (`--ak setup_command=...`), such as starting bm's herdr
   server, and a session name (`--ak session_name=orchestrator`): bm's dispatch tools only run
   in a session with that name.
3. The trial's trace, through pi-meter. Before pi starts, it writes pi-meter's settings file,
   `~/.pi/agent/pi-meter.json`, in the container: the trial's traceparent, the spans folder in
   Harbor's mounted agent log folder, and an OTLP endpoint the container can reach. Every pi
   session reads that file, including workers started in terminal panes, which inherit no
   environment. After pi ends, `pi-meter flush` resends whatever could not be sent live.

anyeval's core knows only the traceparent; pi-meter is known here, in the pi adapter.
Tracing only observes: a failure here is logged and never changes the trial.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
from typing import Annotated, Any

from harbor.agents.installed.pi import Pi, PiOptions
from harbor.agents.options import Cli
from pydantic import Field, field_validator

from anyeval.tracing.otlp_env import agent_otlp_env
from anyeval.tracing.trial_trace import traceparent_for

log = logging.getLogger(__name__)

SETTINGS_DIR = "$HOME/.pi/agent"
CONTAINER_SPANS_DIR = "/logs/agent/spans"


class TracedPiOptions(PiOptions):
    extensions: list[str] = Field(
        default_factory=list,
        description="Extra pi extensions (paths in the container), comma-separated or a list.",
    )
    flush_command: str = Field(
        default="pi-meter flush",
        description="How to run pi-meter's flush in the container, after pi ends.",
    )

    session_name: Annotated[str | None, Cli("--name")] = Field(
        default=None,
        description="Name of the pi session (`pi --name`). bm's orchestrator must be named `orchestrator`.",
    )
    setup_command: str | None = Field(
        default=None,
        description="Shell command run in the container before pi starts. A failure stops the trial.",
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

    async def run(self, instruction, environment, context) -> None:
        traceparent = traceparent_for(self.logs_dir)
        if traceparent is not None:
            await self._quietly(environment, self._settings_command(traceparent), "writing pi-meter settings")
        if self.options.setup_command:
            await self.exec_as_agent(environment, self.options.setup_command)
        if traceparent is None:
            return await super().run(instruction, environment, context)
        try:
            await super().run(instruction, environment, context)
        finally:
            await self._quietly(environment, self.options.flush_command, "running pi-meter flush")

    def _settings_command(self, traceparent: str) -> str:
        settings = {
            "PI_METER_SPANS_DIR": CONTAINER_SPANS_DIR,
            "TRACEPARENT": traceparent,
            **agent_otlp_env(os.environ),
        }
        return (
            f'mkdir -p "{SETTINGS_DIR}" && '
            f"printf '%s' {shlex.quote(json.dumps(settings))} > \"{SETTINGS_DIR}/pi-meter.json\""
        )

    async def _quietly(self, environment, command: str, what: str) -> None:
        try:
            await self.exec_as_agent(environment, command)
        except Exception as error:  # tracing must never change the trial
            log.warning("anyeval: %s failed, the trace may be incomplete: %s", what, error)
