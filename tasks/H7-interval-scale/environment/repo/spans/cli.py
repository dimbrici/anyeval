import sys

from .intervals import merge_intervals


def parse(lines):
    out = []
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            a, b = line.split(",")
            out.append((float(a), float(b)))
    return out


def main(stdin=None, stdout=None):
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for s, e in merge_intervals(parse(stdin)):
        print(f"{s:g},{e:g}", file=stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
