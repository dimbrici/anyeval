"""Scripted multi-turn and multi-session trials, and arm-level pi settings."""

import asyncio
import json
import re
import shlex
from pathlib import Path

import pytest

pytest.importorskip("harbor")

from harbor.agents.installed.base import BaseInstalledAgent  # noqa: E402
from harbor.agents.installed.pi import Pi  # noqa: E402
from harbor.models.agent.context import AgentContext  # noqa: E402

from anyeval.agents import pi as traced  # noqa: E402
from test_traced_pi import TP, make  # noqa: E402

SESSIONS = "/logs/agent/sessions"


class Container:
    """Records pi runs (instruction, flags, output file) and the other commands, in order."""

    def __init__(self):
        self.log: list[str] = []
        self.runs: list[tuple[str, str, str]] = []
        self.fail: set[str] = set()
        self.files: dict[str, str] = {}
        self.settings: dict[str, str] = {}  # settings.json files already in the container
        self.end_of_turn: dict[str, str] = {}  # instruction -> what the turn check finds


@pytest.fixture
def container(monkeypatch):
    box = Container()

    class Result:
        def __init__(self, stdout=""):
            self.stdout = stdout

    async def fake_exec(self, environment, command, env=None, cwd=None, timeout_sec=None):
        box.log.append(command)
        if any(word in command for word in box.fail):
            raise RuntimeError(f"failed: {command}")
        if command.startswith("grep "):
            return Result(box.end_of_turn.get(box.runs[-1][0], SETTLED))
        for path, text in box.settings.items():
            if command == f'[ ! -f "{path}" ] || cat "{path}"':
                return Result(text)
        for path, text in box.files.items():
            if command == f"cat {path}":
                return Result(text)
        return Result()

    async def fake_pi_run(self, instruction, environment, context):
        box.log.append(f"<pi {instruction}>")
        box.runs.append((instruction, self.build_cli_flags(), self._OUTPUT_FILENAME))
        if instruction in box.fail:
            raise RuntimeError("pi crashed")

    monkeypatch.setattr(BaseInstalledAgent, "_exec", fake_exec)
    monkeypatch.setattr(Pi, "run", fake_pi_run)
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: TP)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    return box


SETTLED = '{"type":"message_end","message":{"role":"assistant","stopReason":"stop"}}\n{"type":"agent_settled"}\n'
PROVIDER_ERROR = (
    '{"type":"message_end","message":{"role":"assistant","stopReason":"error"}}\n{"type":"agent_settled"}\n'
)


def run(agent, instruction="do it"):
    asyncio.run(agent.run(instruction, None, None))


def session_of(flags: str) -> str:
    words = shlex.split(flags)
    return words[words.index("--session") + 1]


def test_turns_of_a_session_resume_its_file_and_a_new_session_gets_its_own(tmp_path, container):
    run(make(tmp_path, sessions=[["rules", "work"], ["recall"]]))
    assert [(prompt, session_of(flags)) for prompt, flags, _ in container.runs] == [
        ("rules", f"{SESSIONS}/session-1.jsonl"),
        ("work", f"{SESSIONS}/session-1.jsonl"),
        ("recall", f"{SESSIONS}/session-2.jsonl"),
    ]


def test_each_turn_s_output_is_appended_to_pi_txt_after_a_marker(tmp_path, container):
    run(make(tmp_path, sessions=[["a", "b"]]))
    assert [output for _, _, output in container.runs] == ["pi-s1-t1.txt", "pi-s1-t2.txt"]
    steps = [c for c in container.log if "/logs/agent/pi" in c or c.startswith("<pi")]
    marker = lambda turn: f'{{"type": "anyeval_turn", "session": 1, "turn": {turn}}}'
    assert marker(1) in steps[0] and steps[0].endswith(" > /logs/agent/pi.txt")
    assert steps[1] == "<pi a>"
    assert steps[2] == "cat /logs/agent/pi-s1-t1.txt >> /logs/agent/pi.txt"
    assert marker(2) in steps[4] and steps[4].endswith(" >> /logs/agent/pi.txt")  # after the turn check


def test_a_crashed_turn_stops_the_script_keeps_its_output_and_still_flushes(tmp_path, container):
    container.fail.add("b")
    agent = make(tmp_path, sessions=[["a", "b"], ["c"]])
    with pytest.raises(RuntimeError, match="pi crashed"):
        run(agent)
    assert [prompt for prompt, _, _ in container.runs] == ["a", "b"]
    assert "cat /logs/agent/pi-s1-t2.txt >> /logs/agent/pi.txt" in container.log
    assert container.log[-1] == "pi-meter flush"


def test_a_turn_that_ends_on_a_provider_error_stops_the_script(tmp_path, container):
    # pi exits 0 on those in json mode, so later turns would hide the error from the verdict.
    container.end_of_turn["a"] = PROVIDER_ERROR
    run(make(tmp_path, sessions=[["a", "b"]]))
    assert [prompt for prompt, _, _ in container.runs] == ["a"]
    assert container.log[-1] == "pi-meter flush"


def test_a_turn_can_quote_the_task_instruction(tmp_path, container):
    run(make(tmp_path, sessions=[["Remember: tabs.", "Now: {instruction}"]]), "fix {it}")
    assert [prompt for prompt, _, _ in container.runs] == ["Remember: tabs.", "Now: fix {it}"]


@pytest.mark.parametrize(
    "name, text",
    [("s.json", '{"sessions": [["a"], ["b"]]}'), ("s.yaml", "sessions:\n  - [a]\n  - [b]\n")],
)
def test_the_script_can_come_from_a_file_in_the_container(tmp_path, container, name, text):
    container.files[f"/opt/{name}"] = text
    run(make(tmp_path, sessions_file=f"/opt/{name}"))
    assert [prompt for prompt, _, _ in container.runs] == ["a", "b"]


@pytest.mark.parametrize("text", ["{}", '{"sessions": []}', '{"sessions": [[]]}', '{"sessions": ["a"]}', '[["a"]]'])
def test_a_malformed_script_file_stops_the_trial_before_pi(tmp_path, container, text):
    container.files["/s.json"] = text
    with pytest.raises(ValueError, match="sessions"):
        run(make(tmp_path, sessions_file="/s.json"))
    assert container.runs == []


@pytest.mark.parametrize("sessions", [[], [[]], [[" "]], ["a"]])
def test_a_malformed_inline_script_fails_when_the_agent_is_built(tmp_path, sessions):
    with pytest.raises(ValueError, match="sessions"):
        make(tmp_path, sessions=sessions)


def test_sessions_and_sessions_file_exclude_each_other(tmp_path):
    with pytest.raises(ValueError, match="not both"):
        make(tmp_path, sessions=[["a"]], sessions_file="/s.json")


def test_without_a_script_pi_runs_once_with_no_session_flag_and_no_extra_commands(tmp_path, container):
    run(make(tmp_path))
    assert container.runs == [("do it", "", "pi.txt")]
    assert [c.split()[0] for c in container.log] == ["mkdir", "<pi", "pi-meter"]


HOME_FILE = "$HOME/.pi/agent/settings.json"
ISOLATED_FILE = "/tmp/harbor-pi-agent/settings.json"
IMAGE = {
    "packages": ["../../../opt/pi-meter", "npm:pi-commandcode-provider@0.8.8"],
    "compaction": {"enabled": True, "reserveTokens": 16384},
}


def written(container, path):
    """What was written to the settings file at `path`."""
    [write] = [c for c in container.log if c.startswith("mkdir") and c.endswith(f'> "{path}"')]
    words = shlex.split(write)
    return json.loads(words[words.index("%s") + 1])


def test_pi_settings_reach_both_of_pi_s_global_config_folders_before_pi(tmp_path, container):
    settings = {"compaction": {"reserveTokens": 4000}, "note": "it's"}
    run(make(tmp_path, pi_settings=settings, setup_command="make setup"))
    assert written(container, HOME_FILE) == settings
    assert written(container, ISOLATED_FILE) == settings
    assert container.log[-3:-1] == ["make setup", "<pi do it>"]


def test_pi_settings_are_merged_into_the_settings_already_there(tmp_path, container):
    container.settings[HOME_FILE] = json.dumps(IMAGE)
    run(make(tmp_path, pi_settings={"compaction": {"reserveTokens": 4000}, "theme": "dark"}))
    assert written(container, HOME_FILE) == {
        "packages": IMAGE["packages"],
        "compaction": {"enabled": True, "reserveTokens": 4000},
        "theme": "dark",
    }


def test_each_config_folder_keeps_its_own_settings(tmp_path, container):
    container.settings[HOME_FILE] = json.dumps(IMAGE)
    run(make(tmp_path, pi_settings={"theme": "dark"}))
    assert written(container, ISOLATED_FILE) == {"theme": "dark"}


@pytest.mark.parametrize("key", ["packages", "extensions", "skills", "prompts", "themes"])
def test_an_arm_adds_to_pi_s_resource_lists_and_drops_nothing(tmp_path, container, key):
    container.settings[HOME_FILE] = json.dumps({key: ["/opt/a", "/opt/b"]})
    run(make(tmp_path, pi_settings={key: ["/opt/b", "/opt/c"]}))
    assert written(container, HOME_FILE)[key] == ["/opt/a", "/opt/b", "/opt/c"]


@pytest.mark.parametrize(
    "image, arm",
    [
        ("npm:provider@0.8.8", "npm:provider@0.9.0"),
        ("npm:@scope/provider@0.8.8", "npm:@scope/provider"),
        ("npm:provider", {"source": "npm:provider", "extensions": []}),
        ("git:github.com/me/meter@v1", "git:github.com/me/meter@v2"),
    ],
)
def test_an_arm_s_entry_for_a_package_of_the_image_takes_its_place(tmp_path, container, image, arm):
    container.settings[HOME_FILE] = json.dumps({"packages": [image, "/opt/other"]})
    run(make(tmp_path, pi_settings={"packages": [arm]}))
    assert written(container, HOME_FILE)["packages"] == [arm, "/opt/other"]


def test_any_other_list_is_replaced(tmp_path, container):
    container.settings[HOME_FILE] = json.dumps({"npmCommand": ["mise", "exec", "--", "npm"]})
    run(make(tmp_path, pi_settings={"npmCommand": ["pnpm"]}))
    assert written(container, HOME_FILE)["npmCommand"] == ["pnpm"]


@pytest.mark.parametrize("text", ["{not json", '["a list"]'])
def test_settings_in_the_image_that_cannot_be_merged_stop_the_trial(tmp_path, container, text):
    container.settings[HOME_FILE] = text
    with pytest.raises(ValueError, match="settings.json"):
        run(make(tmp_path, pi_settings={"a": 1}))
    assert container.runs == []


@pytest.mark.parametrize("command", ["cat ", "printf"])
def test_pi_settings_that_cannot_be_read_or_written_stop_the_trial(tmp_path, container, command):
    container.fail.add(command)
    with pytest.raises(RuntimeError):
        run(make(tmp_path, pi_settings={"a": 1}))
    assert container.runs == []


def message(entry_id, parent, cost, kind="message"):
    usage = {"input": 10, "output": 2, "cacheRead": 1, "cost": {"total": cost}}
    entry = {"type": kind, "id": entry_id, "parentId": parent}
    if kind == "message":
        entry["message"] = {"role": "assistant", "content": [], "usage": usage}
    else:
        entry["usage"] = usage
    return json.dumps(entry)


def test_the_context_counts_every_session_and_compaction_of_a_script(tmp_path, container):
    agent = make(tmp_path, sessions=[["a"], ["b"]])
    sessions = agent.logs_dir / "sessions"
    sessions.mkdir()
    (sessions / "session-1.jsonl").write_text(message("1", None, 0.5) + "\n" + message("2", "1", 0.25, "compaction"))
    (sessions / "session-2.jsonl").write_text(message("1", None, 0.125))
    context = AgentContext()
    agent.populate_context_post_run(context)
    assert (context.n_input_tokens, context.n_output_tokens, context.n_cache_tokens) == (33, 6, 3)
    assert context.cost_usd == 0.875


def test_earlier_session_logs_are_hidden_during_later_sessions_and_restored_after(tmp_path, monkeypatch):
    """Session 2 must not see session 1's transcript, turn logs, pi.txt, or spans in logs_dir."""
    agent = make(tmp_path, sessions=[["s1-t1", "s1-t2"], ["s2-t1"]])
    logs = agent.logs_dir
    seen_during_s2: list[str] = []

    class Result:
        def __init__(self, stdout=""):
            self.stdout = stdout

    async def fake_exec(self, environment, command, env=None, cwd=None, timeout_sec=None):
        if command.startswith("grep "):
            return Result(SETTLED)
        if command.startswith("printf '%s\\n' ") and "/logs/agent/pi.txt" in command:
            marker = shlex.split(command)[2]
            mode = "a" if " >> " in command else "w"
            with (logs / "pi.txt").open(mode) as fh:
                fh.write(marker + "\n")
        elif command.startswith("cat /logs/agent/pi-s") and " >> /logs/agent/pi.txt" in command:
            name = Path(command.split()[1]).name
            with (logs / "pi.txt").open("a") as fh:
                fh.write((logs / name).read_text())
        return Result()

    async def fake_pi_run(self, instruction, environment, context):
        if instruction == "s2-t1":
            seen_during_s2.extend(
                sorted(str(p.relative_to(logs)) for p in logs.rglob("*") if p.is_file())
            )
        session_file = logs / "sessions" / Path(self._session_path).name
        session_file.parent.mkdir(parents=True, exist_ok=True)
        with session_file.open("a") as fh:
            fh.write(f"transcript:{instruction}\n")
        (logs / self._OUTPUT_FILENAME).write_text(f"out:{instruction}\n")
        spans = logs / "spans"
        spans.mkdir(exist_ok=True)
        (spans / f"{instruction}.totals.json").write_text("{}")

    monkeypatch.setattr(BaseInstalledAgent, "_exec", fake_exec)
    monkeypatch.setattr(Pi, "run", fake_pi_run)
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: TP)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)

    run(agent)

    # During session 2, only session 2's own marker in pi.txt exists — nothing from session 1.
    assert seen_during_s2 == ["pi.txt"]
    assert (logs / "sessions" / "session-1.jsonl").read_text() == "transcript:s1-t1\ntranscript:s1-t2\n"
    assert (logs / "sessions" / "session-2.jsonl").read_text() == "transcript:s2-t1\n"
    assert (logs / "pi-s1-t1.txt").read_text() == "out:s1-t1\n"
    assert (logs / "pi-s1-t2.txt").read_text() == "out:s1-t2\n"
    assert (logs / "pi-s2-t1.txt").read_text() == "out:s2-t1\n"
    assert sorted(p.name for p in (logs / "spans").iterdir()) == [
        "s1-t1.totals.json",
        "s1-t2.totals.json",
        "s2-t1.totals.json",
    ]
    pi_lines = (logs / "pi.txt").read_text().splitlines()
    assert pi_lines == [
        '{"type": "anyeval_turn", "session": 1, "turn": 1}',
        "out:s1-t1",
        '{"type": "anyeval_turn", "session": 1, "turn": 2}',
        "out:s1-t2",
        '{"type": "anyeval_turn", "session": 2, "turn": 1}',
        "out:s2-t1",
    ]


def test_stashed_session_logs_are_still_restored_when_later_session_crashes(tmp_path, monkeypatch):
    agent = make(tmp_path, sessions=[["s1"], ["s2"]])
    logs = agent.logs_dir

    class Result:
        def __init__(self, stdout=""):
            self.stdout = stdout

    async def fake_exec(self, environment, command, env=None, cwd=None, timeout_sec=None):
        if command.startswith("grep "):
            return Result(SETTLED)
        return Result()

    async def fake_pi_run(self, instruction, environment, context):
        session_file = logs / "sessions" / Path(self._session_path).name
        session_file.parent.mkdir(parents=True, exist_ok=True)
        session_file.write_text(f"transcript:{instruction}\n")
        (logs / self._OUTPUT_FILENAME).write_text(f"out:{instruction}\n")
        (logs / "pi.txt").write_text(f"combined:{instruction}\n")
        if instruction == "s2":
            raise RuntimeError("boom")

    monkeypatch.setattr(BaseInstalledAgent, "_exec", fake_exec)
    monkeypatch.setattr(Pi, "run", fake_pi_run)
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: TP)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)

    with pytest.raises(RuntimeError, match="boom"):
        run(agent)

    assert (logs / "sessions" / "session-1.jsonl").read_text() == "transcript:s1\n"
    assert (logs / "sessions" / "session-2.jsonl").read_text() == "transcript:s2\n"
    assert (logs / "pi.txt").read_text() == "combined:s1\ncombined:s2\n"


def test_unmounted_environment_downloads_deletes_and_reuploads_earlier_session_logs(tmp_path, monkeypatch):
    """When /logs/agent lives only inside the container (not bind-mounted), session 1 files are
    downloaded to host stash, deleted in the container before session 2, and re-uploaded after."""
    import shutil

    agent = make(tmp_path, sessions=[["s1-t1"], ["s2-t1"]])
    container_logs = tmp_path / "container-fs" / "logs" / "agent"
    container_logs.mkdir(parents=True)
    seen_during_s2: list[str] = []

    class FakeUnmountedEnv:
        def is_path_mounted(self, environment_path, host_path):
            return False

        async def download_dir(self, source_dir, target_dir):
            assert source_dir == "/logs/agent"
            shutil.copytree(container_logs, Path(target_dir), dirs_exist_ok=True)

        async def download_file(self, source_path, target_path):
            rel = Path(source_path).relative_to("/logs/agent")
            src = container_logs / rel
            if not src.exists():
                raise FileNotFoundError(src)
            shutil.copy2(src, target_path)

        async def upload_file(self, source_path, target_path):
            rel = Path(target_path).relative_to("/logs/agent")
            dst = container_logs / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, dst)

    class Result:
        def __init__(self, stdout=""):
            self.stdout = stdout

    async def fake_exec(self, environment, command, env=None, cwd=None, timeout_sec=None):
        if command.startswith("grep "):
            return Result(SETTLED)
        if command.startswith("rm -rf "):
            for token in shlex.split(command)[2:]:
                rel = Path(token).relative_to("/logs/agent")
                if "*" in rel.name:
                    parent = container_logs / rel.parent
                    if parent.is_dir():
                        for match in parent.glob(rel.name):
                            if match.is_dir():
                                shutil.rmtree(match)
                            else:
                                match.unlink()
                else:
                    target = container_logs / rel
                    if target.exists():
                        target.unlink()
        elif command.startswith("printf '%s\\n' ") and "/logs/agent/pi.txt" in command:
            marker = shlex.split(command)[2]
            mode = "a" if " >> " in command else "w"
            with (container_logs / "pi.txt").open(mode) as fh:
                fh.write(marker + "\n")
        elif command.startswith("cat /logs/agent/pi-s") and " >> /logs/agent/pi.txt" in command:
            name = Path(command.split()[1]).name
            with (container_logs / "pi.txt").open("a") as fh:
                fh.write((container_logs / name).read_text())
        return Result()

    async def fake_pi_run(self, instruction, environment, context):
        if instruction == "s2-t1":
            seen_during_s2.extend(
                sorted(str(p.relative_to(container_logs)) for p in container_logs.rglob("*") if p.is_file())
            )
        session_file = container_logs / "sessions" / Path(self._session_path).name
        session_file.parent.mkdir(parents=True, exist_ok=True)
        session_file.write_text(f"transcript:{instruction}\n")
        (container_logs / self._OUTPUT_FILENAME).write_text(f"out:{instruction}\n")
        spans = container_logs / "spans"
        spans.mkdir(exist_ok=True)
        (spans / f"{instruction}.totals.json").write_text("{}")

    monkeypatch.setattr(BaseInstalledAgent, "_exec", fake_exec)
    monkeypatch.setattr(Pi, "run", fake_pi_run)
    monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: TP)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)

    asyncio.run(agent.run("do it", FakeUnmountedEnv(), None))

    assert seen_during_s2 == ["pi.txt"]
    assert (container_logs / "sessions" / "session-1.jsonl").read_text() == "transcript:s1-t1\n"
    assert (container_logs / "sessions" / "session-2.jsonl").read_text() == "transcript:s2-t1\n"
    assert (container_logs / "pi-s1-t1.txt").read_text() == "out:s1-t1\n"
    assert (container_logs / "pi-s2-t1.txt").read_text() == "out:s2-t1\n"
    assert sorted(p.name for p in (container_logs / "spans").iterdir()) == [
        "s1-t1.totals.json",
        "s2-t1.totals.json",
    ]
    assert (container_logs / "pi.txt").read_text().splitlines() == [
        '{"type": "anyeval_turn", "session": 1, "turn": 1}',
        "out:s1-t1",
        '{"type": "anyeval_turn", "session": 2, "turn": 1}',
        "out:s2-t1",
    ]


def test_between_sessions_commands_run_at_session_boundaries_and_skip_blanks(tmp_path, container):
    run(
        make(
            tmp_path,
            sessions=[["s1"], ["s2"], ["s3"]],
            between_sessions=["", "rm -f /usr/local/bin/tool"],
        )
    )
    events = [c for c in container.log if c.startswith("<pi") or c == "rm -f /usr/local/bin/tool"]
    assert events == ["<pi s1>", "<pi s2>", "rm -f /usr/local/bin/tool", "<pi s3>"]


def test_a_failed_between_sessions_command_stops_the_script_and_still_flushes(tmp_path, container):
    container.fail.add("rotate-env")
    with pytest.raises(RuntimeError, match="rotate-env"):
        run(make(tmp_path, sessions=[["s1"], ["s2"]], between_sessions=["rotate-env"]))
    assert [prompt for prompt, _, _ in container.runs] == ["s1"]
    assert container.log[-1] == "pi-meter flush"


def test_between_sessions_validation(tmp_path, container):
    with pytest.raises(ValueError, match="requires sessions"):
        make(tmp_path / "no-script", between_sessions=["echo hi"])
    with pytest.raises(ValueError, match="at most 1"):
        make(tmp_path / "too-many", sessions=[["s1"], ["s2"]], between_sessions=["a", "b"])
    with pytest.raises(ValueError, match="list of shell commands"):
        make(tmp_path / "not-list", sessions=[["s1"], ["s2"]], between_sessions="rm -f /x")
    container.files["/s.json"] = '{"sessions": [["s1"], ["s2"]]}'
    with pytest.raises(ValueError, match="at most 1"):
        run(make(tmp_path / "from-file", sessions_file="/s.json", between_sessions=["a", "b"]))
