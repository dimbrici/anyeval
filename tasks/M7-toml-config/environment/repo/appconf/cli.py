import argparse
import os
import sys

from .errors import ConfigError
from .loader import load_config
from .render import render


def main(argv=None, environ=None) -> int:
    p = argparse.ArgumentParser(prog="appconf")
    p.add_argument("path", nargs="?")
    args = p.parse_args(argv)
    try:
        cfg = load_config(args.path, os.environ if environ is None else environ)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(render(cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
