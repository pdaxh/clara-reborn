"""Start Clara in the terminal: `uv run python main.py`."""

import sys

from interfaces.cli import main

if __name__ == "__main__":
    sys.exit(main())
