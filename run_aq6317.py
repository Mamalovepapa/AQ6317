"""Start script for the PyInstaller build (aq6317.spec). For development use: python -m aq6317.app

The app is imported as a package module, so it finds style.qss and the icons next to its own files
in the build folder too.
"""

import sys

from aq6317.app import main

if __name__ == "__main__":
    sys.exit(main())
