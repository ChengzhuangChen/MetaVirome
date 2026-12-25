#!/usr/bin/env python3
"""Prepare a clean FASTA-only MAG directory for iPHoP and GTDB-Tk."""

import argparse
from pathlib import Path
import re
import shutil
import sys


FASTA_SUFFIXES = (".fa", ".fna", ".fasta")


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--copy", action="store_true")
    return parser.parse_args()


def safe_identifier(path: Path) -> str:
    identifier = re.sub(r"[^A-Za-z0-9_.-]+", "_", path.stem).strip("_.-")
    if not identifier:
        raise ValueError(f"Cannot derive a MAG identifier from: {path.name}")
    if identifier.isdigit():
        identifier = f"MAG_{identifier}"
    return identifier


def main() -> int:
    args = parse_arguments()
    if not args.input_dir.is_dir():
        raise FileNotFoundError(f"MAG directory does not exist: {args.input_dir}")
    if args.output_dir.exists() and any(args.output_dir.iterdir()):
        raise FileExistsError(f"Prepared MAG directory is not empty: {args.output_dir}")
    sources = sorted(
        path.resolve()
        for path in args.input_dir.iterdir()
        if path.is_file() and path.suffix.lower() in FASTA_SUFFIXES
    )
    if not sources:
        raise ValueError("MAG directory contains no .fa, .fna, or .fasta files")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    seen = {}
    manifest_lines = ["mag_id\tsource\tprepared_fasta\n"]
    for source in sources:
        identifier = safe_identifier(source)
        if identifier in seen:
            raise ValueError(
                f"Duplicate normalized MAG identifier '{identifier}': "
                f"{seen[identifier]} and {source}"
            )
        seen[identifier] = source
        target = args.output_dir / f"{identifier}.fasta"
        if args.copy:
            shutil.copyfile(source, target)
        else:
            target.symlink_to(source)
        manifest_lines.append(f"{identifier}\t{source}\t{target.resolve()}\n")
    manifest = args.output_dir / "metavirome_mag_manifest.tsv"
    manifest.write_text("".join(manifest_lines), encoding="utf-8")
    print(f"Prepared {len(sources)} MAG FASTA files: {manifest}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"MAG preparation error: {error}", file=sys.stderr)
        raise SystemExit(1)
