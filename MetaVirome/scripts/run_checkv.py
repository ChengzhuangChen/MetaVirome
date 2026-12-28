#!/usr/bin/env python3
"""Run one validated CheckV end_to_end stage."""

import argparse
import csv
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time


REQUIRED_QUALITY_COLUMNS = (
    "contig_id",
    "viral_genes",
    "host_genes",
    "provirus",
)


def require_nonempty_file(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"Required input FASTA does not exist: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"Required input FASTA is empty: {path}")


def fasta_identifiers(path: Path) -> set:
    identifiers = set()
    with path.open(encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, 1):
            line = raw_line.strip()
            if not line or not line.startswith(">"):
                continue
            identifier = line[1:].strip().split()[0] if line[1:].strip() else ""
            if not identifier:
                raise ValueError(f"Empty FASTA identifier at line {line_number}: {path}")
            if identifier in identifiers:
                raise ValueError(f"Duplicate FASTA identifier: {identifier}")
            identifiers.add(identifier)
    if not identifiers:
        raise ValueError(f"Input FASTA contains no records: {path}")
    return identifiers


def validate_quality_summary(path: Path, expected_identifiers=None) -> int:
    if not path.is_file():
        raise RuntimeError(f"CheckV did not create quality_summary.tsv: {path}")
    if path.stat().st_size == 0:
        raise RuntimeError(f"CheckV created an empty quality_summary.tsv: {path}")
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if reader.fieldnames is None:
            raise RuntimeError(f"CheckV quality_summary.tsv has no header: {path}")
        missing = [name for name in REQUIRED_QUALITY_COLUMNS if name not in reader.fieldnames]
        if missing:
            raise RuntimeError(
                "CheckV quality_summary.tsv is missing required columns: "
                + ", ".join(missing)
            )
        identifiers = set()
        for row_number, row in enumerate(reader, 2):
            contig_id = str(row.get("contig_id", "")).strip()
            if not contig_id:
                raise RuntimeError(f"Empty CheckV contig_id at row {row_number}: {path}")
            if contig_id in identifiers:
                raise RuntimeError(f"Duplicate CheckV contig_id: {contig_id}")
            identifiers.add(contig_id)
    if not identifiers:
        raise RuntimeError(
            "CheckV reported zero sequences. Confirm that the input FASTA contains "
            "valid viral nucleotide sequences."
        )
    if expected_identifiers is not None:
        missing = sorted(expected_identifiers - identifiers)
        unexpected = sorted(identifiers - expected_identifiers)
        if missing or unexpected:
            raise RuntimeError(
                "CheckV quality_summary.tsv identifiers do not match the input FASTA. "
                f"Missing CheckV records: {missing[:10]}; "
                f"unexpected CheckV records: {unexpected[:10]}"
            )
    return len(identifiers)


def parse_arguments():
    parser = argparse.ArgumentParser(description="Run CheckV end_to_end with validation.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--keep-tmp", action="store_true")
    parser.add_argument("--quality-copy", type=Path)
    parser.add_argument(
        "--require-complete-id-match",
        action="store_true",
        help="Require CheckV to report exactly one row for every input FASTA record.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    require_nonempty_file(args.input)
    if not args.database.is_dir():
        raise FileNotFoundError(f"CheckV database directory does not exist: {args.database}")
    if args.threads < 1:
        raise ValueError("CheckV threads must be positive")
    executable = shutil.which("checkv")
    if executable is None:
        raise RuntimeError("The checkv executable is unavailable in this environment")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    command = [
        "checkv",
        "end_to_end",
        str(args.input),
        str(args.output_dir),
    ]
    if not args.keep_tmp:
        command.append("--remove_tmp")
    command.extend(("-d", str(args.database), "-t", str(args.threads)))
    print(f"CheckV input FASTA: {args.input}")
    print(f"CheckV input bytes: {args.input.stat().st_size}")
    print(f"CheckV executable: {executable}")
    print(f"CheckV output directory: {args.output_dir}")
    print(f"CheckV database: {args.database}")
    print(f"CheckV threads: {args.threads}")
    print(f"CheckV temporary files: {'retained' if args.keep_tmp else 'removed'}")
    print(
        "CheckV exact input/output identifier validation: "
        + ("enabled" if args.require_complete_id_match else "deferred")
    )
    print(f"Command: {shlex.join(command)}")
    started = time.monotonic()
    try:
        result = subprocess.run(command, check=False)
    except FileNotFoundError as error:
        raise RuntimeError("The checkv executable is unavailable in this environment") from error
    elapsed = time.monotonic() - started
    print(f"CheckV exit code: {result.returncode}")
    print(f"CheckV elapsed seconds: {elapsed:.3f}")
    if result.returncode != 0:
        raise RuntimeError(f"CheckV failed with exit code {result.returncode}")

    quality_summary = args.output_dir / "quality_summary.tsv"
    expected_identifiers = (
        fasta_identifiers(args.input) if args.require_complete_id_match else None
    )
    row_count = validate_quality_summary(quality_summary, expected_identifiers)
    if args.quality_copy is not None:
        args.quality_copy.parent.mkdir(parents=True, exist_ok=True)
        temporary_copy = args.quality_copy.with_suffix(
            args.quality_copy.suffix + ".tmp"
        )
        shutil.copyfile(quality_summary, temporary_copy)
        temporary_copy.replace(args.quality_copy)
        print(f"Canonical CheckV quality table: {args.quality_copy}")
    print(f"Validated CheckV sequences: {row_count}")
    print(f"CheckV quality summary: {quality_summary}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
