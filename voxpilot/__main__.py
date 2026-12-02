"""Allow ``python -m voxpilot``."""

import sys

from voxpilot.cli import main

if __name__ == "__main__":
    sys.exit(main())
