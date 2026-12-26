"""Building eval-plain when a job needs it and it is missing."""

import subprocess
from types import SimpleNamespace

import pytest

from anyeval import images


class Docker:
    """Stands in for the docker CLI: which image exists, its label, and what was run."""

    def __init__(self, exists=False, label="", fail=()):
        self.exists, self.label, self.fail = exists, label, set(fail)
        self.commands: list[list[str]] = []

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        verb = command[2] if command[1] == "image" else command[1]
        if verb in self.fail:
            return subprocess.CompletedProcess(command, 1, "", "daemon says no")
        out = {"ls": "abc123\n" if self.exists else "", "inspect": self.label + "\n"}.get(verb, "")
        return subprocess.CompletedProcess(command, 0, out, "")

    @property
    def builds(self):
        return [c for c in self.commands if c[1] == "build"]


@pytest.fixture
def img(tmp_path):
    folder = tmp_path / "img"
    folder.mkdir()
    (folder / "Dockerfile.plain").write_text("FROM python:3.12-slim\n")
    return folder


def task(tmp_path, name="t", dockerfile="FROM eval-plain:latest\nWORKDIR /app\n", toml=""):
    folder = tmp_path / name
    (folder / "environment").mkdir(parents=True)
    if dockerfile is not None:
        (folder / "environment" / "Dockerfile").write_text(dockerfile)
    (folder / "task.toml").write_text(toml)
    return folder


def job(*paths, datasets=(), type=None, import_path=None):
    return SimpleNamespace(
        tasks=[SimpleNamespace(path=p, git_url=None) for p in paths],
        datasets=[SimpleNamespace(path=p) for p in datasets],
        environment=SimpleNamespace(type=type, import_path=import_path),
    )


@pytest.mark.parametrize(
    "dockerfile",
    [
        "FROM eval-plain\n",
        "FROM eval-plain:latest\n",
        "# base\nfrom --platform=linux/arm64 eval-plain AS base\n",
        "FROM node:24 AS tools\nFROM eval-plain\n",
    ],
)
def test_a_task_built_on_eval_plain_gets_it_built_when_it_is_missing(tmp_path, img, capsys, dockerfile):
    docker = Docker()
    images.ensure_eval_plain(job(task(tmp_path, dockerfile=dockerfile)), run=docker, folder=img)
    [build] = docker.builds
    assert build[:4] == ["docker", "build", "-t", "eval-plain:latest"]
    assert build[-3:] == ["-f", str(img / "Dockerfile.plain"), str(img)]
    assert "building it from" in capsys.readouterr().err


def test_a_task_that_names_it_as_its_prebuilt_image_counts_too(tmp_path, img):
    docker = Docker()
    folder = task(tmp_path, dockerfile=None, toml='[environment]\ndocker_image = "eval-plain"\n')
    images.ensure_eval_plain(job(folder), run=docker, folder=img)
    assert len(docker.builds) == 1


def test_tasks_of_a_local_dataset_count_too(tmp_path, img):
    docker = Docker()
    task(tmp_path / "set", "a")
    images.ensure_eval_plain(job(datasets=[tmp_path / "set"]), run=docker, folder=img)
    assert len(docker.builds) == 1


@pytest.mark.parametrize(
    "dockerfile",
    ["FROM python:3.12-slim\n", "FROM eval-plain:pi-meter-0.5.1\n", "FROM eval-bm\n", "# FROM eval-plain\n"],
)
def test_a_job_that_does_not_use_it_never_calls_docker(tmp_path, img, dockerfile):
    docker = Docker()
    images.ensure_eval_plain(job(task(tmp_path, dockerfile=dockerfile)), run=docker, folder=img)
    assert docker.commands == []


@pytest.mark.parametrize("environment", [{"type": "daytona"}, {"import_path": "my:Env"}])
def test_a_job_that_runs_elsewhere_than_local_docker_never_calls_docker(tmp_path, img, environment):
    docker = Docker()
    images.ensure_eval_plain(job(task(tmp_path), **environment), run=docker, folder=img)
    assert docker.commands == []


def test_an_image_anyeval_built_from_this_dockerfile_is_left_alone_quietly(tmp_path, img, capsys):
    first = Docker()
    folder = task(tmp_path)
    images.ensure_eval_plain(job(folder), run=first, folder=img)
    label = first.builds[0][first.builds[0].index("--label") + 1].split("=", 1)[1]
    capsys.readouterr()
    again = Docker(exists=True, label=label)
    images.ensure_eval_plain(job(folder), run=again, folder=img)
    assert again.builds == [] and capsys.readouterr().err == ""


@pytest.mark.parametrize("label, said", [("0ld", "differs"), ("", "cannot tell"), ("<no value>", "cannot tell")])
def test_an_existing_image_is_never_rebuilt_only_reported(tmp_path, img, capsys, label, said):
    docker = Docker(exists=True, label=label)
    images.ensure_eval_plain(job(task(tmp_path)), run=docker, folder=img)
    message = capsys.readouterr().err
    assert docker.builds == []
    assert said in message and "docker image rm eval-plain:latest" in message


@pytest.mark.parametrize("verb", ["ls", "build"])
def test_a_docker_that_fails_stops_the_run_with_the_reason(tmp_path, img, verb):
    with pytest.raises(images.ImageError, match="docker"):
        images.ensure_eval_plain(job(task(tmp_path)), run=Docker(fail=[verb]), folder=img)


def test_without_the_dockerfile_a_missing_image_stops_the_run(tmp_path):
    with pytest.raises(images.ImageError, match="Dockerfile.plain"):
        images.ensure_eval_plain(job(task(tmp_path)), run=Docker(), folder=tmp_path / "nowhere")
