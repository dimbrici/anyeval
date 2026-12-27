"""Allow `python -m tinytool`."""
import sys

from tinytool.cli import main

if __name__ == "__main__":
    sys.exit(main())
