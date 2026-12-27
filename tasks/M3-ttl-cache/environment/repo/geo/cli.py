import argparse
import json
import sys

from .backend import DictBackend
from .batch import countries, resolve_many
from .lookup import Resolver
from .service import describe


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="geo")
    p.add_argument("--data", required=True, help="JSON file: {key: {city, country}}")
    p.add_argument("--summary", action="store_true")
    p.add_argument("keys", nargs="+")
    args = p.parse_args(argv)
    with open(args.data, encoding="utf-8") as fh:
        resolver = Resolver(DictBackend(json.load(fh)))
    if args.summary:
        res = resolve_many(resolver, args.keys)
        print(f"found={len(res.found)} missing={len(res.missing)} hit_rate={res.hit_rate:.2f}")
        for country, n in countries(res).items():
            print(f"{country}: {n}")
        return 0 if not res.missing else 1
    for key in args.keys:
        print(describe(resolver, key))
    return 0


if __name__ == "__main__":
    sys.exit(main())
