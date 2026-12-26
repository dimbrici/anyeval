"""Scripted multi-turn and multi-session trials, and arm-level pi settings."""

import asyncio
import json
import re
import shlex
import shutil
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


class _Result:
    def __init__(self, stdout=""):
        self.stdout = stdout


class _LogHarness:
    """Simulates a container `/logs/agent` filesystem (mounted or unmounted) for isolation tests."""

    def __init__(self, root: Path, *, mounted: bool):
        self.root = root
        self.mounted = mounted
        self.seen_by_turn: dict[str, list[str]] = {}
        self.commands: list[str] = []
        self.fail_on: set[str] = set()
        self.fail_download_file = False
        self.fail_upload = False
        self.on_turn = None

    def is_path_mounted(self, environment_path, host_path):
        return self.mounted

    async def download_dir(self, source_dir, target_dir):
        assert source_dir == "/logs/agent"
        shutil.copytree(self.root, Path(target_dir), symlinks=True, dirs_exist_ok=True)

    async def download_file(self, source_path, target_path):
        if self.fail_download_file:
            raise RuntimeError("download_file failed")
        rel = Path(source_path).relative_to("/logs/agent")
        src = self.root / rel
        if not src.exists() and not src.is_symlink():
            raise FileNotFoundError(src)
        shutil.copy2(src, target_path, follow_symlinks=False)

    async def upload_file(self, source_path, target_path):
        if self.fail_upload:
            raise RuntimeError("upload_file failed")
        rel = Path(target_path).relative_to("/logs/agent")
        dst = self.root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, dst)

    def _run_cleanup(self, command: str) -> None:
        # Mirrors `_container_cleanup_command` against `self.root` using real `sh -c` with root substituted.
        import subprocess

        rewritten = command.replace("/logs/agent", str(self.root))
        subprocess.run(["sh", "-c", rewritten], check=True)

    def install(self, monkeypatch) -> None:
        harness = self

        async def fake_exec(self, environment, command, env=None, cwd=None, timeout_sec=None):
            harness.commands.append(command)
            if any(word in command for word in harness.fail_on):
                raise RuntimeError(f"failed: {command}")
            if command.startswith("grep "):
                return _Result(SETTLED)
            if command.startswith("[ -f "):
                target = harness.root / "pi.txt"
                return _Result("yes" if (target.is_file() and not target.is_symlink()) else "no")
            if command.startswith("rm -rf ") or command.startswith("[ -L "):
                harness._run_cleanup(command)
                return _Result()
            if command.startswith("mkdir -p /logs/agent"):
                harness._run_cleanup(command)
                return _Result()
            if command.startswith("printf '%s\\n' ") and "/logs/agent/pi.txt" in command:
                marker = shlex.split(command)[2]
                mode = "a" if " >> " in command else "w"
                with (harness.root / "pi.txt").open(mode) as fh:
                    fh.write(marker + "\n")
            elif command.startswith("cat /logs/agent/pi-s") and " >> /logs/agent/pi.txt" in command:
                name = Path(command.split()[1]).name
                src = harness.root / name
                dst = harness.root / "pi.txt"
                if src.is_file() and not src.is_symlink() and not dst.is_symlink():
                    with dst.open("a") as fh:
                        fh.write(src.read_text())
            return _Result()

        async def fake_pi_run(self, instruction, environment, context):
            harness.seen_by_turn[instruction] = sorted(
                str(p.relative_to(harness.root))
                for p in harness.root.rglob("*")
                if p.is_file() or p.is_symlink()
            )
            if harness.on_turn is not None:
                harness.on_turn(self, instruction, harness.root)
                return
            session_file = harness.root / "sessions" / Path(self._session_path).name
            session_file.parent.mkdir(parents=True, exist_ok=True)
            with session_file.open("a") as fh:
                fh.write(f"transcript:{instruction}\n")
            (harness.root / self._OUTPUT_FILENAME).write_text(f"out:{instruction}\n")
            spans = harness.root / "spans"
            spans.mkdir(exist_ok=True)
            (spans / f"{instruction}.totals.json").write_text("{}")

        monkeypatch.setattr(BaseInstalledAgent, "_exec", fake_exec)
        monkeypatch.setattr(Pi, "run", fake_pi_run)
        monkeypatch.setattr(traced, "traceparent_for", lambda logs_dir: TP)
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)


@pytest.mark.parametrize("mounted", [True, False])
def test_earlier_session_logs_spans_subdirs_and_pi_sessions_are_hidden_and_restored(
    tmp_path, monkeypatch, mounted
):
    agent = make(tmp_path, sessions=[["s1-t1", "s1-t2"], ["s2-t1"]])
    root = agent.logs_dir if mounted else (tmp_path / "container-logs")
    root.mkdir(parents=True, exist_ok=True)
    harness = _LogHarness(root, mounted=mounted)

    def on_turn(pi_agent, instruction, log_root):
        sf = log_root / "sessions" / Path(pi_agent._session_path).name
        sf.parent.mkdir(parents=True, exist_ok=True)
        with sf.open("a") as fh:
            fh.write(f"transcript:{instruction}\n")
        (log_root / pi_agent._OUTPUT_FILENAME).write_text(f"out:{instruction}\n")
        (log_root / "spans" / "nested").mkdir(parents=True, exist_ok=True)
        (log_root / "spans" / f"{instruction}.totals.json").write_text(instruction)
        (log_root / "spans" / ".hidden").write_text(instruction)
        (log_root / "spans" / "nested" / f"{instruction}.json").write_text(instruction)
        (log_root / "pi" / "sessions").mkdir(parents=True, exist_ok=True)
        (log_root / "pi" / "sessions" / f"{instruction}.jsonl").write_text(instruction)

    harness.on_turn = on_turn
    harness.install(monkeypatch)
    asyncio.run(agent.run("do it", harness, None))

    assert harness.seen_by_turn["s2-t1"] == ["pi.txt"]
    assert (root / "sessions" / "session-1.jsonl").read_text() == "transcript:s1-t1\ntranscript:s1-t2\n"
    assert (root / "sessions" / "session-2.jsonl").read_text() == "transcript:s2-t1\n"
    assert (root / "pi-s1-t1.txt").read_text() == "out:s1-t1\n"
    assert (root / "pi-s1-t2.txt").read_text() == "out:s1-t2\n"
    assert (root / "pi-s2-t1.txt").read_text() == "out:s2-t1\n"
    assert (root / "spans" / "nested" / "s1-t1.json").read_text() == "s1-t1"
    assert (root / "spans" / "nested" / "s2-t1.json").read_text() == "s2-t1"
    assert (root / "spans" / ".hidden").exists()
    assert (root / "pi" / "sessions" / "s1-t1.jsonl").read_text() == "s1-t1"
    assert (root / "pi.txt").read_text().splitlines() == [
        '{"type": "anyeval_turn", "session": 1, "turn": 1}',
        "out:s1-t1",
        '{"type": "anyeval_turn", "session": 1, "turn": 2}',
        "out:s1-t2",
        '{"type": "anyeval_turn", "session": 2, "turn": 1}',
        "out:s2-t1",
    ]


@pytest.mark.parametrize("mounted", [True, False])
def test_symlink_attacks_in_container_never_read_or_overwrite_host_files(tmp_path, monkeypatch, mounted):
    secret = tmp_path / "host-secret.txt"
    secret.write_text("TOP_SECRET_KEY")
    victim = tmp_path / "host-victim.txt"
    victim.write_text("ORIGINAL_HOST_CONTENT")
    victim_dir = tmp_path / "host-ssh"
    victim_dir.mkdir()

    agent = make(tmp_path / "trial", sessions=[["s1"], ["s2"]])
    root = agent.logs_dir if mounted else (tmp_path / "container-logs")
    root.mkdir(parents=True, exist_ok=True)
    harness = _LogHarness(root, mounted=mounted)

    def on_turn(pi_agent, instruction, log_root):
        sf = log_root / "sessions" / Path(pi_agent._session_path).name
        sf.parent.mkdir(parents=True, exist_ok=True)
        sf.write_text(f"transcript:{instruction}\n")
        (log_root / pi_agent._OUTPUT_FILENAME).write_text(f"out:{instruction}\n")
        if instruction == "s1":
            (log_root / "spans").mkdir(exist_ok=True)
            (log_root / "spans" / "ok.json").write_text("span-s1")
            (log_root / "spans" / "leak.json").symlink_to(secret)
            (log_root / "pi-s1-t9.txt").symlink_to(secret)
        else:
            # Replace pi.txt and spans with symlinks to host targets in session 2
            (log_root / "pi.txt").unlink(missing_ok=True)
            (log_root / "pi.txt").symlink_to(victim)
            if (log_root / "spans").exists():
                shutil.rmtree(log_root / "spans")
            (log_root / "spans").symlink_to(victim_dir)

    harness.on_turn = on_turn
    harness.install(monkeypatch)
    asyncio.run(agent.run("do it", harness, None))

    assert victim.read_text() == "ORIGINAL_HOST_CONTENT"
    assert list(victim_dir.iterdir()) == []
    assert not (root / "spans" / "leak.json").exists()
    assert not (root / "pi-s1-t9.txt").exists()
    if (root / "pi.txt").exists() and not (root / "pi.txt").is_symlink():
        assert "TOP_SECRET_KEY" not in (root / "pi.txt").read_text()


@pytest.mark.parametrize("mounted", [True, False])
def test_stashed_session_logs_are_restored_when_later_session_crashes(tmp_path, monkeypatch, mounted):
    agent = make(tmp_path, sessions=[["s1"], ["s2"]])
    root = agent.logs_dir if mounted else (tmp_path / "container-logs")
    root.mkdir(parents=True, exist_ok=True)
    harness = _LogHarness(root, mounted=mounted)

    def on_turn(pi_agent, instruction, log_root):
        sf = log_root / "sessions" / Path(pi_agent._session_path).name
        sf.parent.mkdir(parents=True, exist_ok=True)
        sf.write_text(f"transcript:{instruction}\n")
        (log_root / pi_agent._OUTPUT_FILENAME).write_text(f"out:{instruction}\n")
        if instruction == "s2":
            raise RuntimeError("boom")

    harness.on_turn = on_turn
    harness.install(monkeypatch)

    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(agent.run("do it", harness, None))

    assert (root / "sessions" / "session-1.jsonl").read_text() == "transcript:s1\n"
    assert (root / "sessions" / "session-2.jsonl").read_text() == "transcript:s2\n"
    assert "out:s1" in (root / "pi.txt").read_text()


def test_unmounted_restore_failure_after_error_does_not_mask_error_and_salvages_logs(tmp_path, monkeypatch):
    agent = make(tmp_path, sessions=[["s1"], ["s2"]])
    container_logs = tmp_path / "container-logs"
    container_logs.mkdir(parents=True)
    harness = _LogHarness(container_logs, mounted=False)

    def on_turn(pi_agent, instruction, log_root):
        sf = log_root / "sessions" / Path(pi_agent._session_path).name
        sf.parent.mkdir(parents=True, exist_ok=True)
        sf.write_text(f"transcript:{instruction}\n")
        (log_root / pi_agent._OUTPUT_FILENAME).write_text(f"out:{instruction}\n")
        if instruction == "s2":
            harness.fail_upload = True
            raise RuntimeError("container died in s2")

    harness.on_turn = on_turn
    harness.install(monkeypatch)

    with pytest.raises(RuntimeError, match="container died in s2"):
        asyncio.run(agent.run("do it", harness, None))

    # Session 1 logs were salvaged directly to host agent.logs_dir before TemporaryDirectory exited.
    assert (agent.logs_dir / "sessions" / "session-1.jsonl").read_text() == "transcript:s1\n"
    assert "out:s1" in (agent.logs_dir / "pi.txt").read_text()


def test_mid_stash_cleanup_failure_does_not_duplicate_pi_txt(tmp_path, monkeypatch):
    agent = make(tmp_path, sessions=[["s1"], ["s2"]])
    container_logs = tmp_path / "container-logs"
    container_logs.mkdir(parents=True)
    harness = _LogHarness(container_logs, mounted=False)
    harness.fail_on.add("rm -rf ")
    harness.install(monkeypatch)

    with pytest.raises(RuntimeError, match="rm -rf "):
        asyncio.run(agent.run("do it", harness, None))

    assert (container_logs / "pi.txt").read_text().count("out:s1") == 1


def test_unmounted_restore_without_spans_does_not_create_empty_spans_dir(tmp_path, monkeypatch):
    agent = make(tmp_path, sessions=[["s1"], ["s2"]])
    container_logs = tmp_path / "container-logs"
    container_logs.mkdir(parents=True)
    harness = _LogHarness(container_logs, mounted=False)

    def on_turn(pi_agent, instruction, log_root):
        sf = log_root / "sessions" / Path(pi_agent._session_path).name
        sf.parent.mkdir(parents=True, exist_ok=True)
        sf.write_text(f"transcript:{instruction}\n")
        (log_root / pi_agent._OUTPUT_FILENAME).write_text(f"out:{instruction}\n")

    harness.on_turn = on_turn
    harness.install(monkeypatch)
    asyncio.run(agent.run("do it", harness, None))
    assert not (container_logs / "spans").exists()


def test_numeric_session_order_preserved_for_ten_or_more_sessions(tmp_path, monkeypatch):
    sessions = [[f"s{i}"] for i in range(1, 12)]
    agent = make(tmp_path, sessions=sessions)
    harness = _LogHarness(agent.logs_dir, mounted=True)
    harness.install(monkeypatch)
    asyncio.run(agent.run("do it", harness, None))

    outputs = [line for line in (agent.logs_dir / "pi.txt").read_text().splitlines() if line.startswith("out:")]
    assert outputs == [f"out:s{i}" for i in range(1, 12)]


def test_between_sessions_runs_after_stashing_and_skips_blanks(tmp_path, monkeypatch):
    agent = make(tmp_path, sessions=[["s1"], ["s2"], ["s3"]], between_sessions=["   ", "rm -f /tool"])
    harness = _LogHarness(agent.logs_dir, mounted=True)
    seen_at_hook: list[str] = []
    harness.install(monkeypatch)

    orig_exec = BaseInstalledAgent._exec

    async def spy_exec(self, environment, command, env=None, cwd=None, timeout_sec=None):
        if command == "rm -f /tool":
            seen_at_hook.extend(
                sorted(str(p.relative_to(agent.logs_dir)) for p in agent.logs_dir.rglob("*") if p.is_file())
            )
        return await orig_exec(self, environment, command, env=env, cwd=cwd, timeout_sec=timeout_sec)

    monkeypatch.setattr(BaseInstalledAgent, "_exec", spy_exec)
    asyncio.run(agent.run("do it", harness, None))

    assert "   " not in harness.commands
    assert "rm -f /tool" in harness.commands
    assert seen_at_hook == []


def test_a_failed_between_sessions_command_stops_the_script_and_restores_logs(tmp_path, monkeypatch):
    agent = make(tmp_path, sessions=[["s1"], ["s2"]], between_sessions=["rotate-env"])
    container_logs = tmp_path / "container-logs"
    container_logs.mkdir(parents=True)
    harness = _LogHarness(container_logs, mounted=False)
    harness.fail_on.add("rotate-env")
    harness.install(monkeypatch)

    with pytest.raises(RuntimeError, match="rotate-env"):
        asyncio.run(agent.run("do it", harness, None))

    assert (container_logs / "sessions" / "session-1.jsonl").read_text() == "transcript:s1\n"
    assert harness.commands[-1] == "pi-meter flush"


def test_between_sessions_validation(tmp_path, container):
    with pytest.raises(ValueError, match="requires sessions"):
        make(tmp_path / "no-script", between_sessions=["echo hi"])
    with pytest.raises(ValueError, match="at most 0"):
        make(tmp_path / "one-session", sessions=[["s1"]], between_sessions=["a"])
    assert make(tmp_path / "one-session-empty", sessions=[["s1"]], between_sessions=[]).options.between_sessions == []
    with pytest.raises(ValueError, match="at most 1"):
        make(tmp_path / "too-many", sessions=[["s1"], ["s2"]], between_sessions=["a", "b"])
    with pytest.raises(ValueError, match="list of shell commands"):
        make(tmp_path / "not-list", sessions=[["s1"], ["s2"]], between_sessions="rm -f /x")
    with pytest.raises(ValueError, match="list of shell commands"):
        make(tmp_path / "non-str", sessions=[["s1"], ["s2"]], between_sessions=[123])
    container.files["/s.json"] = '{"sessions": [["s1"], ["s2"]]}'
    with pytest.raises(ValueError, match="at most 1"):
        run(make(tmp_path / "from-file", sessions_file="/s.json", between_sessions=["a", "b"]))
