#!/usr/bin/env python3
"""Apply the shared contig-length filter before virus identification."""

import argparse
import csv
from datetime import datetime, timezone
from pathlib import Path
import sys
import traceback
from typing import Iterator, List, Tuple


def log_event(message: str) -> None:
    timestamp = datetime.now(timezone.utc).isoformat()
    print(
        f"[{timestamp}] [MetaVirome][LengthFilter] {message}",
        file=sys.stderr,
        flush=True,
    )


def read_fasta(path: Path) -> Iterator[Tuple[str, str]]:
    header = None
    chunks: List[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith(">"):
                if header is not None:
                    yield header, "".join(chunks)
                header = line[1:]
                if not header:
                    raise ValueError(f"{path}: FASTA header cannot be empty")
                chunks = []
            else:
                if header is None:
                    raise ValueError(f"{path}: FASTA sequence appears before header")
                chunks.append(line)
    if header is not None:
        yield header, "".join(chunks)


def write_record(handle, header: str, sequence: str) -> None:
    handle.write(f">{header}\n")
    for start in range(0, len(sequence), 80):
        handle.write(sequence[start : start + 80] + "\n")


def filter_fasta(
    input_fasta: Path,
    output_fasta: Path,
    summary_file: Path,
    minimum_length: int,
) -> Tuple[int, int]:
    """Filter a FASTA and return the input and retained sequence counts."""
    if minimum_length < 1000:
        raise ValueError("minimum_length must be at least 1000 bp")
    if not input_fasta.is_file():
        raise FileNotFoundError(f"Input FASTA does not exist: {input_fasta}")

    output_fasta.parent.mkdir(parents=True, exist_ok=True)
    summary_file.parent.mkdir(parents=True, exist_ok=True)
    temporary_fasta = output_fasta.with_suffix(output_fasta.suffix + ".tmp")
    seen_ids = set()
    input_count = 0
    retained_count = 0
    input_bases = 0
    retained_bases = 0

    try:
        with temporary_fasta.open("w", encoding="utf-8") as output_handle:
            for header, sequence in read_fasta(input_fasta):
                contig_id = header.split()[0]
                if contig_id in seen_ids:
                    raise ValueError(f"Duplicate input FASTA ID: {contig_id}")
                seen_ids.add(contig_id)
                input_count += 1
                input_bases += len(sequence)
                if len(sequence) < minimum_length:
                    continue
                write_record(output_handle, header, sequence)
                retained_count += 1
                retained_bases += len(sequence)
        temporary_fasta.replace(output_fasta)
    except Exception:
        temporary_fasta.unlink(missing_ok=True)
        raise

    with summary_file.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["metric", "value"])
        writer.writerow(["minimum_length_bp", minimum_length])
        writer.writerow(["input_contigs", input_count])
        writer.writerow(["retained_contigs", retained_count])
        writer.writerow(["removed_contigs", input_count - retained_count])
        writer.writerow(["input_bases", input_bases])
        writer.writerow(["retained_bases", retained_bases])

    if input_count == 0:
        raise ValueError(f"Input FASTA has no sequences: {input_fasta}")
    if retained_count == 0:
        raise ValueError(
            f"No contigs are at least {minimum_length} bp; see {summary_file}"
        )
    return input_count, retained_count


def parse_arguments():
    parser = argparse.ArgumentParser(description="Filter contigs by minimum length.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--minimum-length", required=True, type=int)
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    log_event(f"Length-filter step started. Input FASTA: {args.input}")
    log_event(f"Minimum retained length: {args.minimum_length} bp")
    log_event(f"Filtered FASTA output: {args.output}")
    log_event(f"Summary output: {args.summary}")
    input_count, retained_count = filter_fasta(
        args.input,
        args.output,
        args.summary,
        args.minimum_length,
    )
    log_event(
        f"Length filtering completed: retained {retained_count} of "
        f"{input_count} input contigs; removed {input_count - retained_count}."
    )
    log_event(f"Validated filtered FASTA size: {args.output.stat().st_size} bytes")
    log_event("Length-filter step completed successfully.")
    print(f"Length filter retained {retained_count} of {input_count} contigs")
    print(args.output)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        log_event(f"ERROR {type(error).__name__}: {error}")
        traceback.print_exc(file=sys.stderr)
        raise SystemExit(1)
