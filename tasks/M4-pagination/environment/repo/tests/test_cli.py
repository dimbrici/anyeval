from tasklog.cli import main


def test_list_all(db, capsys):
    assert main(["--db", db, "list"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 8 and lines[1].endswith("task 1")


def test_list_status(db, capsys):
    assert main(["--db", db, "list", "--status", "done"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 4


def test_done_unknown(db, capsys):
    assert main(["--db", db, "done", "99"]) == 1
    assert "no task #99" in capsys.readouterr().err


def test_add(db, capsys):
    assert main(["--db", db, "add", "new one"]) == 0
    assert capsys.readouterr().out == "added #8\n"
