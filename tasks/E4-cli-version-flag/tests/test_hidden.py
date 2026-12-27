import os
import subprocess
import sys

import pytest

import tinytool
from tinytool.cli import main


def test_version_flag_prints_name_and_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out == f"tinytool {tinytool.__version__}\n"


def test_version_is_read_at_runtime(monkeypatch, capsys):
    monkeypatch.setattr(tinytool, "__version__", "9.8.7")
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out == "tinytool 9.8.7\n"


def test_module_entry_point_prints_version():
    proc = subprocess.run(
        [sys.executable, "-m", "tinytool", "--version"],
        capture_output=True, text=True, cwd=os.getcwd(),
    )
    assert proc.returncode == 0
    assert proc.stdout == f"tinytool {tinytool.__version__}\n"
    assert proc.stderr == ""


def test_hello_subcommand_still_works(capsys):
    assert main(["hello", "Grace"]) == 0
    assert capsys.readouterr().out == "Hello, Grace!\n"


def test_help_still_lists_hello(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "hello" in capsys.readouterr().out
