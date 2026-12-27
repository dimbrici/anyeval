"""Command-line entry point for tinytool."""
import argparse

import tinytool


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tinytool", description="Tiny demo CLI.")
    parser.add_argument(
        "--version",
        action="version",
        version=f"{parser.prog} {tinytool.__version__}",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    hello = commands.add_parser("hello", help="print a greeting")
    hello.add_argument("name")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "hello":
        print(f"Hello, {args.name}!")
    return 0
