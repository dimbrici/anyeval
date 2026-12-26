"""Build `eval-plain` when a job needs it and Docker does not have it.

Harbor builds each task's own Dockerfile but not the base it starts from. Only local tasks
and local datasets are looked at. An image that exists is never rebuilt: anyeval labels what
it builds with a hash of the Dockerfile, and says so when an image no longer matches.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

IMAGE = "eval-plain:latest"
NAMES = {"eval-plain", IMAGE}
LABEL = "anyeval.dockerfile"
# Only there in a source checkout: the image is not part of the installed package.
FOLDER = Path(__file__).resolve().parents[2] / "eval" / "img"
_FROM = re.compile(r"^\s*FROM\s+(?:--\S+\s+)*(\S+)", re.IGNORECASE | re.MULTILINE)


class ImageError(RuntimeError):
    """A needed image is missing and could not be built."""


def ensure_eval_plain(config: Any, *, run: Callable[..., Any] = subprocess.run, folder: Path = FOLDER) -> None:
    """Build `eval-plain` if a task of the job starts from it and it is missing."""
    if not (_on_local_docker(config) and any(_uses_it(task) for task in _local_tasks(config))):
        return
    dockerfile = folder / "Dockerfile.plain"
    wanted = hashlib.sha256(dockerfile.read_bytes()).hexdigest()[:16] if dockerfile.is_file() else None
    if _docker(run, "image", "ls", "-q", IMAGE).strip():
        if wanted is not None:
            _report_drift(run, wanted)
        return
    if wanted is None:
        raise ImageError(f"{IMAGE} is missing and there is no {dockerfile} to build it from")
    _say(f"{IMAGE} is missing, building it from {dockerfile}. This takes a few minutes, once.")
    command = ["docker", "build", "-t", IMAGE, "--label", f"{LABEL}={wanted}", "-f", str(dockerfile), str(folder)]
    if run(command).returncode != 0:  # not captured: the build's progress is shown as it runs
        raise ImageError(f"docker build of {IMAGE} failed, see its output above")


def _report_drift(run: Callable[..., Any], wanted: str) -> None:
    built = _docker(run, "image", "inspect", "--format", f'{{{{index .Config.Labels "{LABEL}"}}}}', IMAGE).strip()
    if built == wanted:
        return
    why = (
        "anyeval did not build it, so it cannot tell whether it matches eval/img/Dockerfile.plain"
        if built in ("", "<no value>")
        else "it differs from eval/img/Dockerfile.plain, which changed since it was built"
    )
    _say(f"using the existing {IMAGE}: {why}. To have it rebuilt: docker image rm {IMAGE}")


def _docker(run: Callable[..., Any], *args: str) -> str:
    result = run(["docker", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise ImageError(f"docker {' '.join(args[:2])} failed: {result.stderr.strip()}")
    return result.stdout


def _on_local_docker(config: Any) -> bool:
    environment = config.environment
    return environment.import_path is None and environment.type in (None, "docker")


def _local_tasks(config: Any) -> Iterator[Path]:
    for task in config.tasks:
        if task.path is not None and task.git_url is None:
            yield Path(task.path)
    for dataset in config.datasets:
        path = getattr(dataset, "path", None)
        if path is not None and Path(path).is_dir():
            yield from (child for child in Path(path).iterdir() if child.is_dir())


def _uses_it(task: Path) -> bool:
    """Whether the task's image is, or is built on, `eval-plain`."""
    dockerfile, toml = task / "environment" / "Dockerfile", task / "task.toml"
    prebuilt = None
    if toml.is_file():
        try:
            prebuilt = tomllib.loads(toml.read_text()).get("environment", {}).get("docker_image")
        except tomllib.TOMLDecodeError:
            pass  # Harbor reports a broken task itself
    if prebuilt is not None:
        return prebuilt in NAMES
    return dockerfile.is_file() and any(base in NAMES for base in _FROM.findall(dockerfile.read_text()))


def _say(message: str) -> None:
    print(f"anyeval: {message}", file=sys.stderr, flush=True)
