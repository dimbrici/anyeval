import argparse
import sys

from .formatting import format_item, format_table
from .models import Item
from .store import Store


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="inventory")
    p.add_argument("--db", required=True, help="path to the JSON data file")
    sub = p.add_subparsers(dest="command", required=True)

    ls = sub.add_parser("list", help="list items")
    ls.add_argument("--tag", help="only items carrying this tag")

    show = sub.add_parser("show", help="show one item")
    show.add_argument("sku")

    add = sub.add_parser("add", help="add or replace an item")
    add.add_argument("sku")
    add.add_argument("name")
    add.add_argument("qty", type=int)
    add.add_argument("price", type=float)
    add.add_argument("--tag", action="append", default=[])
    return p


def cmd_list(args, store: Store) -> int:
    print(format_table(store.all(args.tag)))
    return 0


def cmd_show(args, store: Store) -> int:
    item = store.get(args.sku)
    if item is None:
        print(f"error: no such item: {args.sku}", file=sys.stderr)
        return 1
    print(format_item(item))
    return 0


def cmd_add(args, store: Store) -> int:
    if args.qty < 0 or args.price < 0:
        print("error: qty and price must be >= 0", file=sys.stderr)
        return 2
    store.add(Item(args.sku, args.name, args.qty, args.price, tuple(args.tag)))
    store.save()
    print(f"added {args.sku}")
    return 0


HANDLERS = {"list": cmd_list, "show": cmd_show, "add": cmd_add}


def main(argv=None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    return HANDLERS[args.command](args, Store(args.db))
