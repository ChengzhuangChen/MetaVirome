#!/usr/bin/env python3
"""Validate and publish stable names for vRhyme best-bin outputs."""

import argparse
import csv
from pathlib import Path
import shutil
import sys


def parse_arguments():
    parser = argparse.ArgumentParser(description="Publish canonical vRhyme outputs.")
    parser.add_argument("--raw-output", required=True, type=Path)
    parser.add_argument("--membership", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--bins-dir", required=True, type=Path)
    parser.add_argument("--workflow-summary", required=True, type=Path)
    return parser.parse_args()


def unique_table(path: Path, pattern: str, label: str) -> Path:
    matches = sorted(item for item in path.glob(pattern) if item.is_file())
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected one {label} matching {pattern!r}, found {len(matches)}"
        )
    if matches[0].stat().st_size == 0:
        raise RuntimeError(f"{label} is empty: {matches[0]}")
    return matches[0]


def validate_tsv(path: Path, label: str) -> int:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t")
        header = next(reader, None)
        if header is None or len(header) < 2:
            raise RuntimeError(f"{label} has an invalid TSV header: {path}")
        return sum(1 for row in reader if row and any(field.strip() for field in row))


def main() -> int:
    args = parse_arguments()
    if not args.raw_output.is_dir():
        raise FileNotFoundError(f"vRhyme output directory is missing: {args.raw_output}")
    source_membership = unique_table(
        args.raw_output, "vRhyme_best_bins.*.membership.tsv", "membership table"
    )
    source_summary = unique_table(
        args.raw_output, "vRhyme_best_bins.*.summary.tsv", "summary table"
    )
    source_bins = args.raw_output / "vRhyme_best_bins_fasta"
    if not source_bins.is_dir():
        raise FileNotFoundError(f"Best-bin FASTA directory is missing: {source_bins}")
    membership_rows = validate_tsv(source_membership, "Membership table")
    summary_rows = validate_tsv(source_summary, "Summary table")
    fasta_files = sorted(
        item for item in source_bins.iterdir()
        if item.is_file() and item.suffix.lower() in (".fa", ".fna", ".fasta")
    )
    empty_fastas = [item for item in fasta_files if item.stat().st_size == 0]
    if empty_fastas:
        raise RuntimeError("Empty vRhyme bin FASTA files: " + ", ".join(str(item) for item in empty_fastas))

    for target in (args.membership, args.summary, args.workflow_summary):
        target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_membership, args.membership)
    shutil.copy2(source_summary, args.summary)
    if args.bins_dir.exists() or args.bins_dir.is_symlink():
        raise FileExistsError(f"Canonical bins directory already exists: {args.bins_dir}")
    shutil.copytree(source_bins, args.bins_dir)
    temporary = args.workflow_summary.with_suffix(args.workflow_summary.suffix + ".tmp")
    temporary.write_text(
        "metric\tvalue\n"
        f"source_membership\t{source_membership}\n"
        f"source_summary\t{source_summary}\n"
        f"membership_data_rows\t{membership_rows}\n"
        f"summary_data_rows\t{summary_rows}\n"
        f"bin_fasta_files\t{len(fasta_files)}\n",
        encoding="utf-8",
    )
    temporary.replace(args.workflow_summary)
    print(f"Canonical membership table: {args.membership}")
    print(f"Canonical summary table: {args.summary}")
    print(f"Canonical best-bin FASTA directory: {args.bins_dir}")
    print(f"Best-bin FASTA files: {len(fasta_files)}")
    print(f"Workflow summary: {args.workflow_summary}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
