#!/usr/bin/env python3
"""Print the scoreboard of shipped tasks (same as `python -m acf score`)."""
import sys

from acf.score import main

if __name__ == "__main__":
    sys.exit(main())
