#!/usr/bin/env python3
"""Normalize nucleotide vOTUs for AntiDefenseFinder and preserve ID mapping."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Iterable, Iterator, Optional, Tuple


IUPAC_DNA = frozenset("ACGTRYSWKMBDHVN")


def fasta_records(path: Path) -> Iterator[Tuple[str, str]]:
    """Yield full FASTA headers and upper-case sequences."""
    header = None
    parts = []
    with path.open(encoding="utf-8-sig") as handle:
        for line_number, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line:
                continue
            if line.startswith(">"):
                if header is not None:
                    yield header, "".join(parts).upper()
                header = line[1:].strip()
                parts = []
            elif header is None:
                raise ValueError(
                    f"Sequence data occurs before the first FASTA header at line {line_number}"
                )
            else:
                parts.append("".join(line.split()))
    if header is not None:
        yield header, "".join(parts).upper()


def prepare_input(source: Path, output_fasta: Path, id_map: Path) -> int:
    """Write safe replicon IDs and return the number of vOTUs."""
    output_fasta.parent.mkdir(parents=True, exist_ok=True)
    id_map.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    count = 0
    with output_fasta.open("w", encoding="utf-8") as fasta_handle, id_map.open(
        "w", encoding="utf-8", newline=""
    ) as map_handle:
        writer = csv.writer(map_handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["safe_id", "vOTU_id", "original_header", "length_bp"])
        for count, (header, sequence) in enumerate(fasta_records(source), 1):
            if not header:
                raise ValueError("An empty FASTA header was found")
            identifier = header.split()[0]
            if identifier in seen:
                raise ValueError(
                    f"Duplicate vOTU ID cannot be mapped unambiguously: {identifier}"
                )
            seen.add(identifier)
            if not sequence:
                raise ValueError(f"Empty nucleotide sequence: {identifier}")
            invalid = sorted(set(sequence) - IUPAC_DNA)
            if invalid:
                raise ValueError(
                    f"Invalid nucleotide characters in {identifier}: {''.join(invalid)}"
                )
            safe_id = f"MVV{count:07d}"
            writer.writerow([safe_id, identifier, header, len(sequence)])
            fasta_handle.write(f">{safe_id}\n")
            for start in range(0, len(sequence), 80):
                fasta_handle.write(sequence[start : start + 80] + "\n")
    if count == 0:
        raise ValueError(f"No FASTA records were found in {source}")
    return count


def parse_arguments(argv: Optional[Iterable[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Normalize nucleotide vOTUs for an AntiDefenseFinder gembase run."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-fasta", required=True, type=Path)
    parser.add_argument("--id-map", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: Optional[Iterable[str]] = None) -> int:
    args = parse_arguments(argv)
    count = prepare_input(args.input, args.output_fasta, args.id_map)
    print(f"Prepared vOTUs: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
