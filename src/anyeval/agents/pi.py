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
4. A script of turns and sessions (`--ak sessions=...` or `sessions_file=...`) in place of the
   single prompt. Each turn is one Harbor pi run on the session's own file, so later turns resume
   it and a new session starts without the earlier transcript, in the same working folder.
   `agent/pi.txt` holds every turn, each after a marker line, so the verdict can judge the last
   one. The script stops at the first turn that fails or does not end normally.
5. Pi settings per arm (`--ak pi_settings=...`), such as compaction thresholds, merged into the
   settings the image already has.

anyeval's core knows only the traceparent; pi-meter is known here, in the pi adapter.
Tracing only observes: a failure here is logged and never changes the trial.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import shutil
import tempfile
from pathlib import Path, PurePosixPath
from typing import Annotated, Any

import yaml
from harbor.agents.installed.pi import Pi, PiOptions
from harbor.agents.options import Cli
from pydantic import Field, TypeAdapter, ValidationError, field_validator, model_validator

from anyeval.agents.pi_settings import merge_settings, parse_settings
from anyeval.tracing.otlp_env import agent_otlp_env
from anyeval.tracing.trial_trace import traceparent_for
from anyeval.verdict import TURN_MARKER, parse_agent_end

log = logging.getLogger(__name__)

SETTINGS_DIR = "$HOME/.pi/agent"
CONTAINER_SPANS_DIR = "/logs/agent/spans"
# Pi's global config folders: its default, and the one Harbor's pi agent switches to for a
# custom endpoint or MCP servers. Project settings (`.pi/settings.json`) would be ignored,
# because `pi -p` does not trust the project.
CONFIG_DIRS = (SETTINGS_DIR, "/tmp/harbor-pi-agent")
SESSIONS_DIRNAME = "sessions"
INSTRUCTION_PLACEHOLDER = "{instruction}"

Script = list[list[str]]


def _check_script(sessions: Any) -> Script:
    """`sessions` as a list of sessions, each a non-empty list of non-blank prompts."""
    try:
        script = TypeAdapter(Script).validate_python(sessions, strict=True)
    except ValidationError:
        script = []
    if not script or not all(turns and all(turn.strip() for turn in turns) for turns in script):
        raise ValueError(
            "sessions must be a non-empty list of sessions, each a non-empty list of prompts: "
            f"{sessions!r}"
        )
    return script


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
    sessions: Script | None = Field(
        default=None,
        description=(
            "Scripted trial: a list of sessions, each a list of prompts, run in place of the task's "
            "instruction. `{instruction}` in a prompt stands for that instruction."
        ),
    )
    sessions_file: str | None = Field(
        default=None,
        description='JSON or YAML file in the container holding `{"sessions": [...]}`.',
    )
    between_sessions: list[str] | None = Field(
        default=None,
        description=(
            "Shell commands run in the container between consecutive scripted sessions: "
            "entry 0 runs after session 1 and before session 2. A failure stops the trial."
        ),
    )
    pi_settings: dict[str, Any] | None = Field(
        default=None,
        description="Settings for this arm, merged into pi's global settings.json in the image.",
    )

    @field_validator("sessions", mode="before")
    @classmethod
    def _script(cls, value: Any) -> Any:
        return None if value is None else _check_script(value)

    @field_validator("between_sessions", mode="before")
    @classmethod
    def _between_sessions(cls, value: Any) -> Any:
        if value is None:
            return None
        try:
            return TypeAdapter(list[str]).validate_python(value, strict=True)
        except ValidationError as error:
            raise ValueError(f"between_sessions must be a list of shell commands: {value!r}") from error

    @model_validator(mode="after")
    def _one_script(self) -> "TracedPiOptions":
        if self.sessions is not None and self.sessions_file is not None:
            raise ValueError("set sessions or sessions_file, not both")
        if self.between_sessions is not None:
            if self.sessions is None and self.sessions_file is None:
                raise ValueError("between_sessions requires sessions or sessions_file")
            if self.sessions is not None:
                _check_between_sessions(self.between_sessions, len(self.sessions))
        return self

    @field_validator("extensions", mode="before")
    @classmethod
    def _split(cls, value: Any) -> Any:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


class TracedPi(Pi):
    options_model = TracedPiOptions
    options: TracedPiOptions
    _session_path: str | None = None  # set while a scripted turn runs

    @staticmethod
    def name() -> str:
        return "traced-pi"

    def build_cli_flags(self) -> str:
        flags = [super().build_cli_flags()]
        flags += [f"--extension {shlex.quote(path)}" for path in self.options.extensions]
        if self._session_path:
            flags.append(f"--session {shlex.quote(self._session_path)}")
        return " ".join(flag for flag in flags if flag)

    async def run(self, instruction, environment, context) -> None:
        traceparent = traceparent_for(self.logs_dir)
        if traceparent is not None:
            await self._quietly(environment, self._settings_command(traceparent), "writing pi-meter settings")
        if self.options.pi_settings is not None:
            await self._write_pi_settings(environment, self.options.pi_settings)
        if self.options.setup_command:
            await self.exec_as_agent(environment, self.options.setup_command)
        try:
            if self._scripted:
                await self._run_script(instruction, environment, context)
            else:
                await super().run(instruction, environment, context)
        finally:
            if traceparent is not None:
                await self._quietly(environment, self.options.flush_command, "running pi-meter flush")

    async def _write_pi_settings(self, environment, arm: dict[str, Any]) -> None:
        for folder in CONFIG_DIRS:
            path = f"{folder}/settings.json"
            found = await self.exec_as_agent(environment, f'[ ! -f "{path}" ] || cat "{path}"')
            settings = merge_settings(parse_settings(found.stdout or "", path), arm)
            await self.exec_as_agent(
                environment,
                f"mkdir -p \"{folder}\" && printf '%s' {shlex.quote(json.dumps(settings))} > \"{path}\"",
            )

    @property
    def _scripted(self) -> bool:
        return self.options.sessions is not None or self.options.sessions_file is not None

    async def _load_script(self, environment) -> Script:
        path = self.options.sessions_file
        if path is None:
            return self.options.sessions
        result = await self.exec_as_agent(environment, f"cat {shlex.quote(path)}")
        data = json.loads(result.stdout) if path.endswith(".json") else yaml.safe_load(result.stdout)
        return _check_script(data.get("sessions") if isinstance(data, dict) else None)

    async def _run_script(self, instruction, environment, context) -> None:
        script = await self._load_script(environment)
        between = self.options.between_sessions or []
        _check_between_sessions(between, len(script))
        with tempfile.TemporaryDirectory(prefix="anyeval-sessions-") as stash_root:
            stash_dir = Path(stash_root)
            try:
                for session, turns in enumerate(script, start=1):
                    redirect = ">"
                    path = self.environment_logs_dir / SESSIONS_DIRNAME / f"session-{session}.jsonl"
                    for turn, prompt in enumerate(turns, start=1):
                        marker = json.dumps({"type": TURN_MARKER, "session": session, "turn": turn})
                        log_path = shlex.quote(str(self.environment_logs_dir / self._OUTPUT_FILENAME))
                        await self.exec_as_agent(
                            environment, f"printf '%s\\n' {shlex.quote(marker)} {redirect} {log_path}"
                        )
                        redirect = ">>"
                        prompt = prompt.replace(INSTRUCTION_PLACEHOLDER, instruction)
                        output = f"pi-s{session}-t{turn}.txt"
                        await self._run_turn(prompt, output, path, environment, context)
                        if not await self._ended_normally(environment, self.environment_logs_dir / output):
                            log.warning(
                                "anyeval: session %d turn %d did not end normally, stopping the script",
                                session,
                                turn,
                            )
                            return
                    if session < len(script):
                        await self._stash_session(environment, stash_dir, session)
                        if session - 1 < len(between) and between[session - 1].strip():
                            await self.exec_as_agent(environment, between[session - 1])
            finally:
                await self._restore_sessions(environment, stash_dir)

    async def _run_turn(self, prompt: str, output: str, session: PurePosixPath, environment, context) -> None:
        """One Harbor pi run on `session`, its output appended to pi.txt even when it fails."""
        logs = self.environment_logs_dir
        append = f"cat {shlex.quote(str(logs / output))} >> {shlex.quote(str(logs / self._OUTPUT_FILENAME))}"
        self._session_path, self._OUTPUT_FILENAME = str(session), output
        try:
            await super().run(prompt, environment, context)
        finally:
            del self._session_path, self._OUTPUT_FILENAME
            await self._quietly(environment, append, "appending a turn's output to pi.txt")

    async def _ended_normally(self, environment, output: PurePosixPath) -> bool:
        """Whether the verdict would accept this turn: pi exits 0 on a provider error in json mode."""
        result = await self.exec_as_agent(
            environment,
            "grep -E '\"type\":\"(message_end|agent_settled|auto_retry_end)\"' "
            f"{shlex.quote(str(output))} | tail -n 20 || true",
        )
        return parse_agent_end(result.stdout or "").settled

    def populate_context_post_run(self, context) -> None:
        """A script's usage is in all of its session files; Harbor reads only one."""
        files = sorted((self.logs_dir / SESSIONS_DIRNAME).glob("session-*.jsonl")) if self._scripted else []
        if not files:
            return super().populate_context_post_run(context)
        used = [m for path in files for m in self._accounting_metrics(list(self._read_events(path)), 0)]
        context.n_input_tokens = sum(m.prompt_tokens or 0 for m in used)
        context.n_output_tokens = sum(m.completion_tokens or 0 for m in used)
        context.n_cache_tokens = sum(m.cached_tokens or 0 for m in used)
        costs = [m.cost_usd for m in used if m.cost_usd is not None]
        context.cost_usd = sum(costs) if costs else None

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

    def _is_logs_mounted(self, environment) -> bool:
        return environment is None or bool(environment.is_path_mounted(self.environment_logs_dir, self.logs_dir))

    async def _stash_session(self, environment, stash_dir: Path, session: int) -> None:
        if self._is_logs_mounted(environment):
            _stash_session_logs(self.logs_dir, stash_dir, session, self._OUTPUT_FILENAME)
            return
        snapshot = stash_dir / f"s{session}"
        snapshot.mkdir(parents=True, exist_ok=True)
        await environment.download_dir(str(self.environment_logs_dir), snapshot)
        env_logs = shlex.quote(str(self.environment_logs_dir))
        out_name = shlex.quote(self._OUTPUT_FILENAME)
        await self.exec_as_agent(
            environment,
            f"rm -rf {env_logs}/{SESSIONS_DIRNAME}/session-{session}.jsonl "
            f"{env_logs}/pi-s{session}-t*.txt "
            f"{env_logs}/{out_name} "
            f"{env_logs}/spans/*",
        )

    async def _restore_sessions(self, environment, stash_dir: Path) -> None:
        if self._is_logs_mounted(environment):
            _restore_session_logs(self.logs_dir, stash_dir, self._OUTPUT_FILENAME)
            return
        snapshots = sorted(
            (p for p in stash_dir.glob("s*") if p.is_dir() and p.name[1:].isdigit()),
            key=lambda p: int(p.name[1:]),
        )
        if not snapshots:
            return
        env_logs = shlex.quote(str(self.environment_logs_dir))
        await self.exec_as_agent(environment, f"mkdir -p {env_logs}/{SESSIONS_DIRNAME} {env_logs}/spans")
        final_pi = stash_dir / "pi-final.txt"
        try:
            await environment.download_file(str(self.environment_logs_dir / self._OUTPUT_FILENAME), final_pi)
        except Exception:
            pass
        pi_parts: list[bytes] = []
        for snap in snapshots:
            session_num = int(snap.name[1:])
            session_file = snap / SESSIONS_DIRNAME / f"session-{session_num}.jsonl"
            if session_file.is_file():
                await environment.upload_file(
                    session_file, str(self.environment_logs_dir / SESSIONS_DIRNAME / session_file.name)
                )
            for turn_log in sorted(snap.glob(f"pi-s{session_num}-t*.txt")):
                if turn_log.is_file():
                    await environment.upload_file(turn_log, str(self.environment_logs_dir / turn_log.name))
            spans_dir = snap / "spans"
            if spans_dir.is_dir():
                for entry in sorted(spans_dir.iterdir()):
                    if entry.is_file():
                        await environment.upload_file(
                            entry, str(self.environment_logs_dir / "spans" / entry.name)
                        )
            snap_pi = snap / self._OUTPUT_FILENAME
            if snap_pi.is_file():
                pi_parts.append(snap_pi.read_bytes())
        if final_pi.is_file():
            pi_parts.append(final_pi.read_bytes())
        if pi_parts:
            merged = stash_dir / "pi-merged.txt"
            merged.write_bytes(b"".join(pi_parts))
            await environment.upload_file(merged, str(self.environment_logs_dir / self._OUTPUT_FILENAME))


def _check_between_sessions(between: list[str], session_count: int) -> None:
    max_gaps = max(session_count - 1, 0)
    if len(between) > max_gaps:
        raise ValueError(
            f"between_sessions has {len(between)} entries for {session_count} sessions "
            f"(at most {max_gaps})"
        )


def _move(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))


def _stash_session_logs(logs_dir: Path, stash_dir: Path, session: int, output_filename: str) -> None:
    """Move a finished session's files out of the mounted logs dir before the next session starts."""
    session_file = logs_dir / SESSIONS_DIRNAME / f"session-{session}.jsonl"
    if session_file.exists():
        _move(session_file, stash_dir / SESSIONS_DIRNAME / session_file.name)
    for turn_log in logs_dir.glob(f"pi-s{session}-t*.txt"):
        _move(turn_log, stash_dir / turn_log.name)
    combined = logs_dir / output_filename
    if combined.exists():
        _move(combined, stash_dir / f"pi-session-{session}.txt")
    spans_dir = logs_dir / "spans"
    if spans_dir.is_dir():
        for entry in list(spans_dir.iterdir()):
            _move(entry, stash_dir / "spans" / f"s{session}" / entry.name)


def _restore_session_logs(logs_dir: Path, stash_dir: Path, output_filename: str) -> None:
    """Restore stashed session logs and reassemble `pi.txt` in session order."""
    stashed_sessions = stash_dir / SESSIONS_DIRNAME
    if stashed_sessions.is_dir():
        for entry in stashed_sessions.iterdir():
            _move(entry, logs_dir / SESSIONS_DIRNAME / entry.name)
    for turn_log in stash_dir.glob("pi-s*-t*.txt"):
        _move(turn_log, logs_dir / turn_log.name)
    stashed_spans = stash_dir / "spans"
    if stashed_spans.is_dir():
        for session_spans in stashed_spans.iterdir():
            if session_spans.is_dir():
                for entry in session_spans.iterdir():
                    _move(entry, logs_dir / "spans" / entry.name)
    stashed_combined = sorted(
        stash_dir.glob("pi-session-*.txt"),
        key=lambda p: int(p.stem.rsplit("-", 1)[1]),
    )
    if stashed_combined:
        combined = logs_dir / output_filename
        parts = [part.read_bytes() for part in stashed_combined]
        if combined.exists():
            parts.append(combined.read_bytes())
        combined.write_bytes(b"".join(parts))
