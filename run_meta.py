#!/usr/bin/env python
"""MetaVirome command-line entry point.

Examples:
    python run_meta.py --help
    python run_meta.py main-run --help
    python run_meta.py run votus-host-prediction --help
"""

import sys
import os

# Ensure MetaVirome parent dir is on sys.path
_here = os.path.dirname(os.path.abspath(__file__))
_parent = os.path.dirname(_here)
if _parent not in sys.path:
    sys.path.insert(0, _parent)

from MetaVirome.cli import main

if __name__ == "__main__":
    main()
