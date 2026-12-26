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
        if len(script) == 1:
            await self._run_session_turns(1, script[0], instruction, environment, context)
            return
        stashed: list[int] = []
        failed = False
        with tempfile.TemporaryDirectory(prefix="anyeval-sessions-") as stash_root:
            stash_dir = Path(stash_root)
            try:
                for session, turns in enumerate(script, start=1):
                    ok = await self._run_session_turns(session, turns, instruction, environment, context)
                    if not ok:
                        return
                    if session < len(script):
                        await self._stash_session(environment, stash_dir, session)
                        stashed.append(session)
                        if session - 1 < len(between) and between[session - 1].strip():
                            await self.exec_as_agent(environment, between[session - 1])
            except BaseException:
                failed = True
                raise
            finally:
                if stashed:
                    try:
                        await self._restore_sessions(environment, stash_dir, stashed)
                    except Exception as restore_error:
                        if not self._is_logs_mounted(environment):
                            _restore_local_snapshots(self.logs_dir, stash_dir, stashed, self._OUTPUT_FILENAME)
                        if failed:
                            log.warning(
                                "anyeval: failed to restore stashed session logs after error: %s",
                                restore_error,
                            )
                        else:
                            raise

    async def _run_session_turns(
        self, session: int, turns: list[str], instruction: str, environment, context
    ) -> bool:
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
                return False
        return True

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
        snapshot = stash_dir / f"s{session}"
        if self._is_logs_mounted(environment):
            _extract_session_snapshot(self.logs_dir, snapshot, session, self._OUTPUT_FILENAME, move=True)
            return
        raw = stash_dir / f"raw-{session}"
        raw.mkdir(parents=True, exist_ok=True)
        try:
            await environment.download_dir(str(self.environment_logs_dir), raw)
            _extract_session_snapshot(raw, snapshot, session, self._OUTPUT_FILENAME, move=False)
            await self.exec_as_agent(
                environment,
                _container_cleanup_command(self.environment_logs_dir, session, self._OUTPUT_FILENAME),
            )
        except BaseException:
            shutil.rmtree(snapshot, ignore_errors=True)
            raise
        finally:
            shutil.rmtree(raw, ignore_errors=True)

    async def _restore_sessions(self, environment, stash_dir: Path, sessions: list[int]) -> None:
        if self._is_logs_mounted(environment):
            _restore_local_snapshots(self.logs_dir, stash_dir, sessions, self._OUTPUT_FILENAME)
            return
        env_logs = self.environment_logs_dir
        out_path = shlex.quote(str(env_logs / self._OUTPUT_FILENAME))
        exists_check = await self.exec_as_agent(
            environment, f"[ -f {out_path} ] && [ ! -L {out_path} ] && printf yes || printf no"
        )
        final_pi = stash_dir / "pi-final.txt"
        has_final_pi = (exists_check.stdout or "").strip() == "yes"
        if has_final_pi:
            await environment.download_file(str(env_logs / self._OUTPUT_FILENAME), final_pi)

        upload_items: list[tuple[Path, PurePosixPath]] = []
        needed_dirs: set[PurePosixPath] = set()
        pi_parts: list[bytes] = []
        for session in sessions:
            snap = stash_dir / f"s{session}"
            for rel, src in _snapshot_restore_files(snap, self._OUTPUT_FILENAME):
                target = env_logs / rel
                upload_items.append((src, target))
                needed_dirs.add(target.parent)
            snap_pi = snap / self._OUTPUT_FILENAME
            if not _has_symlink_component(snap_pi, snap) and snap_pi.is_file():
                pi_parts.append(snap_pi.read_bytes())

        if needed_dirs:
            dir_cmds = []
            for d in sorted(needed_dirs):
                qd = shlex.quote(str(d))
                dir_cmds.append(f"[ -L {qd} ] && rm -f {qd} || true")
            quoted = " ".join(shlex.quote(str(d)) for d in sorted(needed_dirs))
            await self.exec_as_agent(environment, "; ".join(dir_cmds) + f"; mkdir -p {quoted}")
        for src, target in upload_items:
            await environment.upload_file(src, str(target))

        if has_final_pi and not final_pi.is_symlink() and final_pi.is_file():
            pi_parts.append(final_pi.read_bytes())
        if pi_parts:
            await self.exec_as_agent(environment, f"[ -L {out_path} ] && rm -f {out_path} || true")
            merged = stash_dir / "pi-merged.txt"
            merged.write_bytes(b"".join(pi_parts))
            await environment.upload_file(merged, str(env_logs / self._OUTPUT_FILENAME))


def _check_between_sessions(between: list[str], session_count: int) -> None:
    max_gaps = max(session_count - 1, 0)
    if len(between) > max_gaps:
        entry_word = "entry" if len(between) == 1 else "entries"
        session_word = "session" if session_count == 1 else "sessions"
        raise ValueError(
            f"between_sessions has {len(between)} {entry_word} for {session_count} {session_word} "
            f"(at most {max_gaps})"
        )


def _container_cleanup_command(env_logs: PurePosixPath, session: int, output_filename: str) -> str:
    logs = shlex.quote(str(env_logs))
    session_file = shlex.quote(str(env_logs / SESSIONS_DIRNAME / f"session-{session}.jsonl"))
    output_file = shlex.quote(str(env_logs / output_filename))
    turn_pattern = shlex.quote(f"pi-s{session}-t*.txt")
    spans_dir = shlex.quote(str(env_logs / "spans"))
    pi_sessions = shlex.quote(str(env_logs / "pi" / SESSIONS_DIRNAME))
    return (
        f"rm -rf {session_file} {output_file} && "
        f"find {logs} -maxdepth 1 -name {turn_pattern} -exec rm -rf {{}} + && "
        f"if [ -d {spans_dir} ]; then find {spans_dir} -mindepth 1 -maxdepth 1 -exec rm -rf {{}} +; fi && "
        f"if [ -d {pi_sessions} ]; then find {pi_sessions} -mindepth 1 -maxdepth 1 -exec rm -rf {{}} +; fi"
    )


def _has_symlink_component(path: Path, root: Path) -> bool:
    if root.is_symlink():
        return True
    try:
        rel = path.relative_to(root)
    except ValueError:
        return True
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _ensure_safe_dir(directory: Path, root: Path) -> bool:
    if root.is_symlink():
        return False
    try:
        rel = directory.relative_to(root)
    except ValueError:
        return False
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            return False
        if current.exists() and not current.is_dir():
            return False
        if not current.exists():
            current.mkdir()
    return True


def _transfer_regular_file(src: Path, src_root: Path, dst: Path, dst_root: Path, *, move: bool) -> None:
    if _has_symlink_component(src, src_root):
        if move and src.is_symlink():
            src.unlink()
        return
    if not src.is_file():
        return
    if not _ensure_safe_dir(dst.parent, dst_root):
        log.warning("anyeval: skipping restore into unsafe path %s", dst)
        return
    if dst.is_symlink() or dst.exists():
        return
    if move:
        shutil.move(str(src), str(dst))
    else:
        shutil.copy2(src, dst)


def _transfer_subtree(src_dir: Path, src_root: Path, dst_dir: Path, dst_root: Path, *, move: bool) -> None:
    if _has_symlink_component(src_dir, src_root):
        if move and src_dir.is_symlink():
            src_dir.unlink()
        return
    if not src_dir.is_dir():
        return
    for entry in sorted(src_dir.iterdir()):
        target = dst_dir / entry.name
        if entry.is_symlink():
            if move:
                entry.unlink()
            continue
        if entry.is_dir():
            _transfer_subtree(entry, src_root, target, dst_root, move=move)
            if move:
                try:
                    entry.rmdir()
                except OSError:
                    pass
        elif entry.is_file():
            _transfer_regular_file(entry, src_root, target, dst_root, move=move)


def _extract_session_snapshot(
    src_root: Path, snap_root: Path, session: int, output_filename: str, *, move: bool
) -> None:
    """Capture one finished session's files into `snap_root`, ignoring symlinks."""
    if src_root.is_symlink() or not src_root.is_dir():
        return
    snap_root.mkdir(parents=True, exist_ok=True)
    _transfer_regular_file(
        src_root / SESSIONS_DIRNAME / f"session-{session}.jsonl",
        src_root,
        snap_root / SESSIONS_DIRNAME / f"session-{session}.jsonl",
        snap_root,
        move=move,
    )
    for turn_log in sorted(src_root.glob(f"pi-s{session}-t*.txt")):
        _transfer_regular_file(turn_log, src_root, snap_root / turn_log.name, snap_root, move=move)
    _transfer_regular_file(
        src_root / output_filename, src_root, snap_root / output_filename, snap_root, move=move
    )
    _transfer_subtree(src_root / "spans", src_root, snap_root / "spans", snap_root, move=move)
    _transfer_subtree(
        src_root / "pi" / SESSIONS_DIRNAME,
        src_root,
        snap_root / "pi" / SESSIONS_DIRNAME,
        snap_root,
        move=move,
    )


def _snapshot_restore_files(snap_root: Path, output_filename: str) -> list[tuple[PurePosixPath, Path]]:
    """All regular non-symlink files in `snap_root` other than `output_filename`, as relative paths."""
    if not snap_root.is_dir():
        return []
    files: list[tuple[PurePosixPath, Path]] = []
    for root, dirs, names in os.walk(snap_root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not (Path(root) / d).is_symlink())
        for name in sorted(names):
            full = Path(root) / name
            if full.is_symlink() or not full.is_file():
                continue
            rel = PurePosixPath(*full.relative_to(snap_root).parts)
            if rel == PurePosixPath(output_filename):
                continue
            files.append((rel, full))
    return files


def _restore_local_snapshots(
    logs_dir: Path, stash_dir: Path, sessions: list[int], output_filename: str
) -> None:
    """Restore stashed session snapshots into `logs_dir` and reassemble `pi.txt` safely."""
    if logs_dir.is_symlink():
        log.warning("anyeval: refusing to restore session logs into symlinked logs_dir %s", logs_dir)
        return
    logs_dir.mkdir(parents=True, exist_ok=True)
    pi_parts: list[bytes] = []
    for session in sessions:
        snap = stash_dir / f"s{session}"
        for rel, src in _snapshot_restore_files(snap, output_filename):
            _transfer_regular_file(src, snap, logs_dir / Path(*rel.parts), logs_dir, move=True)
        snap_pi = snap / output_filename
        if not _has_symlink_component(snap_pi, snap) and snap_pi.is_file():
            pi_parts.append(snap_pi.read_bytes())

    if not pi_parts:
        return
    combined = logs_dir / output_filename
    if combined.is_symlink():
        combined.unlink()
    elif combined.is_dir():
        log.warning("anyeval: refusing to overwrite directory at %s", combined)
        return
    elif combined.is_file():
        pi_parts.append(combined.read_bytes())
    combined.write_bytes(b"".join(pi_parts))
