import argparse
import math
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
    ls.add_argument("--page", type=int)
    ls.add_argument("--page-size", type=int)

    add = sub.add_parser("add")
    add.add_argument("title")

    done = sub.add_parser("done")
    done.add_argument("id", type=int)
    return p


def _usage_error(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 2


def cmd_list(args, store: Store) -> int:
    tasks = store.list(args.status)
    if args.page is None and args.page_size is None:
        print(format_tasks(tasks))
        return 0
    page = 1 if args.page is None else args.page
    size = 10 if args.page_size is None else args.page_size
    if size < 1 or size > 100:
        return _usage_error("--page-size must be between 1 and 100")
    if page < 1:
        return _usage_error("--page must be >= 1")
    pages = max(1, math.ceil(len(tasks) / size))
    if page > pages:
        return _usage_error(f"--page {page} is out of range (1..{pages})")
    start = (page - 1) * size
    print(format_tasks(tasks[start:start + size]))
    print(f"page {page} of {pages}")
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
