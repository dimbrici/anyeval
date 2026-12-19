from inventory.cli import main


def test_list_human(db, capsys):
    assert main(["--db", db, "list"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("SKU")
    assert out.rstrip().endswith("Total value: 324.00")


def test_show_missing(db, capsys):
    assert main(["--db", db, "show", "ZZZ"]) == 1
    assert "no such item" in capsys.readouterr().err


def test_add_then_show(db, capsys):
    assert main(["--db", db, "add", "D1", "Drill", "3", "20", "--tag", "tool"]) == 0
    assert main(["--db", db, "show", "D1"]) == 0
    assert "Drill" in capsys.readouterr().out
