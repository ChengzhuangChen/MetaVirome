#!/usr/bin/env python3
"""Print current MetaVirome host-prediction command examples."""

import argparse


def basic_example() -> str:
    """Return a basic host-prediction command using clustered vOTUs."""
    return """MetaVirome run votus-host-prediction \\
  --input_votus /data/vOTUs.fasta \\
  --output_dir /data/host_prediction \\
  --db_dir /data/MetaVirome_db \\
  --conda_env_dir /data/MetaVirome_conda_environments \\
  --threads 16"""


def mag_example() -> str:
    """Return a MAG command with automatic GTDB-Tk classification."""
    return """MetaVirome run votus-host-prediction \\
  --input_votus /data/vOTUs.fasta \\
  --output_dir /data/host_prediction_mag \\
  --db_dir /data/MetaVirome_db \\
  --conda_env_dir /data/MetaVirome_conda_environments \\
  --mag_dir /data/MAGs \\
  --threads 16"""


def parse_arguments():
    """Parse the example selector."""
    parser = argparse.ArgumentParser(
        description="Print a MetaVirome host-prediction CLI example."
    )
    parser.add_argument(
        "--mode",
        choices=("basic", "mag", "all"),
        default="all",
        help="Select the example to print.",
    )
    return parser.parse_args()


def main() -> int:
    """Print one or both examples."""
    args = parse_arguments()
    if args.mode in ("basic", "all"):
        print("Basic mode:\n")
        print(basic_example())
    if args.mode == "all":
        print("\n")
    if args.mode in ("mag", "all"):
        print("MAG-enhanced mode:\n")
        print(mag_example())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
