#!/usr/bin/env python3
"""Select FASTA records by identifiers and preserve the requested order."""

import argparse
from pathlib import Path
import sys


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="Select source FASTA records whose IDs occur in a representative FASTA."
    )
    parser.add_argument("--representatives", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def read_fasta(path: Path):
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"FASTA is missing or empty: {path}")
    records = []
    identifier = None
    description = None
    sequence = []
    seen = set()
    with path.open(encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line:
                continue
            if line.startswith(">"):
                if identifier is not None:
                    if not sequence:
                        raise ValueError(f"Empty FASTA sequence: {identifier}")
                    records.append((identifier, description, "".join(sequence)))
                description = line[1:].strip()
                identifier = description.split(maxsplit=1)[0] if description else ""
                if not identifier or identifier in seen:
                    raise ValueError(
                        f"Empty or duplicate FASTA identifier at line {line_number}: {path}"
                    )
                seen.add(identifier)
                sequence = []
            else:
                if identifier is None:
                    raise ValueError(
                        f"Sequence data before the first header at line {line_number}: {path}"
                    )
                sequence.append(line)
    if identifier is not None:
        if not sequence:
            raise ValueError(f"Empty FASTA sequence: {identifier}")
        records.append((identifier, description, "".join(sequence)))
    if not records:
        raise ValueError(f"FASTA contains no records: {path}")
    return records


def write_record(handle, description: str, sequence: str) -> None:
    handle.write(f">{description}\n")
    for start in range(0, len(sequence), 80):
        handle.write(sequence[start:start + 80] + "\n")


def main() -> int:
    args = parse_arguments()
    requested = [identifier for identifier, _, _ in read_fasta(args.representatives)]
    source_records = {
        identifier: (description, sequence)
        for identifier, description, sequence in read_fasta(args.source)
    }
    missing = [identifier for identifier in requested if identifier not in source_records]
    if missing:
        raise ValueError(
            "Representative identifiers are missing from the alternate FASTA: "
            + ", ".join(missing[:10])
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for identifier in requested:
            description, sequence = source_records[identifier]
            write_record(handle, description, sequence)
    temporary.replace(args.output)
    print(f"Selected FASTA records: {len(requested)}")
    print(f"Output FASTA: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
