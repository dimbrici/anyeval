"""Tiny scripted driver used for manual experiments."""
import sys

from .editor import Editor


def run_script(lines):
    ed = Editor()
    for line in lines:
        cmd, _, arg = line.partition(" ")
        if cmd == "type":
            ed.insert(arg)
        elif cmd == "bs":
            ed.backspace(int(arg or 1))
        elif cmd == "move":
            ed.move_cursor(int(arg))
    return ed.text


if __name__ == "__main__":
    print(run_script(sys.stdin.read().splitlines()))
