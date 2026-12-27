import argparse
import sys

from .formatting import format_tasks
from .models import STATUSES
from .store import Store


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tasklog")
    p.add_argument("--db", required=True)
    sub = p.add_subparsers(dest="command", required=True)

    ls = sub.add_parser("list")
    ls.add_argument("--status", choices=STATUSES)

    add = sub.add_parser("add")
    add.add_argument("title")

    done = sub.add_parser("done")
    done.add_argument("id", type=int)
    return p


def cmd_list(args, store: Store) -> int:
    print(format_tasks(store.list(args.status)))
    return 0


def cmd_add(args, store: Store) -> int:
    task = store.add(args.title)
    store.save()
    print(f"added #{task.id}")
    return 0


def cmd_done(args, store: Store) -> int:
    task = store.get(args.id)
    if task is None:
        print(f"error: no task #{args.id}", file=sys.stderr)
        return 1
    task.status = "done"
    store.save()
    print(f"done #{task.id}")
    return 0


HANDLERS = {"list": cmd_list, "add": cmd_add, "done": cmd_done}


def main(argv=None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    return HANDLERS[args.command](args, Store(args.db))
