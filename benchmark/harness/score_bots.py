"""Score a game's bots against each other and save scores_<game>.json and .md."""

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.league import main

if __name__ == "__main__":
    main(report_prefix="scores")
