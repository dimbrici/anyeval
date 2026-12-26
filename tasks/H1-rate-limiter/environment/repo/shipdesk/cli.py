"""Command line interface."""
import argparse
import json
import sys

from .client import ApiClient
from .errors import ShipDeskError
from .transport import FakeTransport


def build_parser():
    p = argparse.ArgumentParser(prog="shipdesk")
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("order_id", type=int)
    l = sub.add_parser("list")
    l.add_argument("--status")
    s = sub.add_parser("ship")
    s.add_argument("order_id", type=int)
    return p


def main(argv=None, client=None, out=None, err=None):
    out = out or sys.stdout
    err = err or sys.stderr
    args = build_parser().parse_args(argv)
    client = client or ApiClient(FakeTransport())
    try:
        if args.command == "fetch":
            data = client.get_order(args.order_id)
        elif args.command == "list":
            data = client.list_orders(args.status)
        else:
            data = client.ship_order(args.order_id)
    except ShipDeskError as exc:
        print(f"error: {exc}", file=err)
        return 1
    print(json.dumps(data, sort_keys=True), file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
