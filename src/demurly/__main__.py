"""Allow ``python -m demurly`` to behave like the installed console script."""

from __future__ import annotations

import sys

from demurly.cli.main import main

if __name__ == "__main__":
    sys.exit(main())
