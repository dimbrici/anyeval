import sys

from .repl import Session


def main(stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    session = Session()
    for line in stdin:
        out = session.run_line(line.rstrip("\n"))
        if out:
            print(out, file=stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
