import argparse
import sys

from .pipeline import run
from .report import render


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("csv_file")
    p.add_argument("--json", dest="json_file")
    p.add_argument("--base", default="USD")
    a = p.parse_args(argv)
    csv_text = open(a.csv_file).read()
    json_text = open(a.json_file).read() if a.json_file else None
    print(render(run(csv_text, json_text, a.base)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
