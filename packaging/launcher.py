"""Entry script of the frozen app (PyInstaller needs a file, not ``-m nightexpress``)."""

import sys

from nightexpress.__main__ import main

sys.exit(main())
