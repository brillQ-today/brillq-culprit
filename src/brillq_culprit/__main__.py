"""`python -m brillq_culprit` runs the same command line tool as `brillq-culprit`."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
