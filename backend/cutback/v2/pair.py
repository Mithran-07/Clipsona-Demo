"""Issue a short-lived pairing code on the operator's terminal only."""

import sys

from .api import database_path
from .store import initialize, pairing_code

if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.exit("Run make pair-v2 in an interactive local terminal.")
    path = database_path()
    initialize(path)
    print("Single-use pairing code (expires in five minutes):", pairing_code(path))
