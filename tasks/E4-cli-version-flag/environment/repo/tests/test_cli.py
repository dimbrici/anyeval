from tinytool.cli import build_parser, main


def test_hello_prints_greeting(capsys):
    assert main(["hello", "Ada"]) == 0
    assert capsys.readouterr().out == "Hello, Ada!\n"


def test_parser_program_name():
    assert build_parser().prog == "tinytool"
