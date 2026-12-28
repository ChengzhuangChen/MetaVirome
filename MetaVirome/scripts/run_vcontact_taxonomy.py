#!/usr/bin/env python3
"""Run vConTACT3 and expose a stable path for the assignment table."""

import argparse
from pathlib import Path
import shutil
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--assignments", type=Path, required=True)
    parser.add_argument("--threads", type=int, required=True)
    args = parser.parse_args()
    args.output_dir.parent.mkdir(parents=True, exist_ok=True)
    if args.output_dir.exists():
        raise FileExistsError(f"Refusing to reuse existing results: {args.output_dir}")
    subprocess.run([
        "vcontact3", "run", "--nucleotide", str(args.input),
        "--db-path", str(args.database), "--db-version", "230",
        "--db-domain", "prokaryotes", "--threads", str(args.threads),
        "--output", str(args.output_dir),
    ], check=True)
    tables = [p for p in args.output_dir.rglob("final_assignments.csv")
              if p.is_file() and p.stat().st_size]
    if len(tables) != 1:
        raise ValueError(f"Expected one non-empty final_assignments.csv in {args.output_dir}")
    shutil.copyfile(tables[0], args.assignments)


if __name__ == "__main__":
    main()
