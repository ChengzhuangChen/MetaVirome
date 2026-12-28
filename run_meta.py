#!/usr/bin/env python
"""MetaVirome command-line entry point.

Examples:
    python run_meta.py --help
    python run_meta.py main-run --help
    python run_meta.py run votus-host-prediction --help
"""

from MetaVirome.cli import main

if __name__ == "__main__":
    main()
