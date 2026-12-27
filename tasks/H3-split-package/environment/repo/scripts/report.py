"""Print a report for a timesheet file: python scripts/report.py sheet.txt"""
import sys

import lib
import lib.util


def main(path):
    with open(path) as fh:
        sheet = lib.parse_timesheet(fh.read(), skip_invalid=True)
    print(lib.format_report(sheet, title=lib.util.slugify("Weekly Report")))


if __name__ == "__main__":
    main(sys.argv[1])
