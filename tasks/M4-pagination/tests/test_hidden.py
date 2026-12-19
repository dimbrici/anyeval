import json

import pytest

from tasklog.cli import main


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "tasks.json"
    recs = [{"id": i, "title": f"task {i}", "status": "done" if i % 3 == 0 else "open"}
            for i in range(1, 26)]  # 25 tasks, 8 done
    path.write_text(json.dumps(recs))
    return str(path)


def run(capsys, db, *argv):
    rc = main(["--db", db, "list", *argv])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def test_no_flags_unchanged(db, capsys):
    rc, out, _ = run(capsys, db)
    lines = out.splitlines()
    assert rc == 0 and len(lines) == 26 and not any(l.startswith("page ") for l in lines)


def test_defaults_when_one_flag_given(db, capsys):
    rc, out, _ = run(capsys, db, "--page-size", "10")
    lines = out.splitlines()
    assert rc == 0 and lines[-1] == "page 1 of 3"
    assert lines[1].endswith("task 1") and lines[-2].endswith("task 10") and len(lines) == 12
    rc, out, _ = run(capsys, db, "--page", "2")
    lines = out.splitlines()
    assert lines[-1] == "page 2 of 3" and lines[1].endswith("task 11") and lines[-2].endswith("task 20")


def test_last_partial_page(db, capsys):
    rc, out, _ = run(capsys, db, "--page", "3", "--page-size", "10")
    lines = out.splitlines()
    assert rc == 0 and lines[0].split() == ["ID", "STATUS", "TITLE"]
    assert [l.split()[0] for l in lines[1:-1]] == ["21", "22", "23", "24", "25"]
    assert lines[-1] == "page 3 of 3"


def test_exact_multiple(db, capsys):
    rc, out, _ = run(capsys, db, "--page", "5", "--page-size", "5")
    assert rc == 0 and out.splitlines()[-1] == "page 5 of 5"
    rc, out, err = run(capsys, db, "--page", "6", "--page-size", "5")
    assert rc == 2 and out == "" and "--page" in err and err.startswith("error:")


def test_status_filter_applied_before_paging(db, capsys):
    rc, out, _ = run(capsys, db, "--status", "done", "--page", "2", "--page-size", "3")
    lines = out.splitlines()
    assert rc == 0 and lines[-1] == "page 2 of 3"
    assert [l.split()[0] for l in lines[1:-1]] == ["12", "15", "18"]


def test_empty_result(db, capsys):
    rc, out, _ = run(capsys, db, "--status", "open", "--page-size", "100")
    assert rc == 0 and out.splitlines()[-1] == "page 1 of 1"
    import tasklog.store as s
    empty = db + ".empty"
    open(empty, "w").write("[]")
    rc, out, _ = run(capsys, empty, "--page", "1")
    assert rc == 0 and out == "No tasks.\npage 1 of 1\n"
    rc, out, err = run(capsys, empty, "--page", "2")
    assert rc == 2 and out == "" and "--page" in err


@pytest.mark.parametrize("argv,opt", [
    (["--page", "0"], "--page"),
    (["--page", "-1"], "--page"),
    (["--page-size", "0"], "--page-size"),
    (["--page-size", "101"], "--page-size"),
    (["--page-size", "-5"], "--page-size"),
    (["--page", "4", "--page-size", "10"], "--page"),
])
def test_validation_errors(db, capsys, argv, opt):
    rc, out, err = run(capsys, db, *argv)
    assert rc == 2
    assert out == ""
    assert err.strip().splitlines()[-1].startswith("error:") or "error:" in err
    assert opt in err


@pytest.mark.parametrize("argv", [["--page", "x"], ["--page-size", "1.5"], ["--page", ""]])
def test_non_integer(db, capsys, argv):
    rc, out, err = run(capsys, db, *argv)
    assert rc == 2 and out == "" and argv[0] in err


def test_boundaries_valid(db, capsys):
    rc, out, _ = run(capsys, db, "--page-size", "100")
    assert rc == 0 and out.splitlines()[-1] == "page 1 of 1" and len(out.splitlines()) == 27
    rc, out, _ = run(capsys, db, "--page-size", "1", "--page", "25")
    assert rc == 0 and out.splitlines()[-1] == "page 25 of 25"
