#!/usr/bin/env python3
"""Validate and publish an assembler FASTA under a stable file name."""

import argparse
from pathlib import Path
import shutil
import tempfile


def validate_fasta(path: Path) -> int:
    """Return the number of non-empty FASTA records or raise an error."""
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"Assembler output is missing or empty: {path}")
    records = 0
    has_sequence = False
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, line in enumerate(handle, 1):
            value = line.strip()
            if not value:
                continue
            if value.startswith(">"):
                if records and not has_sequence:
                    raise RuntimeError(
                        f"FASTA record before line {line_number} has no sequence: {path}"
                    )
                records += 1
                has_sequence = False
            elif records == 0:
                raise RuntimeError(f"Sequence appears before the first FASTA header: {path}")
            else:
                has_sequence = True
    if records == 0 or not has_sequence:
        raise RuntimeError(f"Assembler output contains no complete FASTA records: {path}")
    return records


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--sample-id", required=True)
    args = parser.parse_args()

    record_count = validate_fasta(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=args.output.parent,
        prefix=args.output.name + ".",
        suffix=".tmp",
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        shutil.copyfile(args.input, temporary_path)
        temporary_path.replace(args.output)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
    print(
        f"Published {record_count} assembled FASTA records for "
        f"{args.sample_id}: {args.output}"
    )


if __name__ == "__main__":
    main()
