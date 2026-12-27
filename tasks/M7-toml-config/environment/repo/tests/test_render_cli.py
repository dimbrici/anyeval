from appconf.cli import main
from appconf.render import redact, render
from appconf.loader import load_config


def test_redact():
    assert redact("postgres://bob:secret@db/x") == "postgres://bob:***@db/x"
    assert redact(5) == 5


def test_render_sorted():
    text = render(load_config(environ={"APP_DB__URL": "pg://u:pw@h/d"}))
    assert text.index("[db]") < text.index("[log]") < text.index("[server]")
    assert "url = 'pg://u:***@h/d'" in text


def test_cli_errors(tmp_path, capsys):
    assert main([str(tmp_path / "nope.ini")], environ={}) == 1
    assert "not found" in capsys.readouterr().err
    assert main([], environ={}) == 0
