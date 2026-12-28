#!/usr/bin/env python3
"""Validate MMseqs2 clustering and publish canonical MetaVirome vOTU files."""

import argparse
import csv
from collections import Counter
from pathlib import Path
import shutil
import sys


def fasta_identifiers(path: Path):
    if not path.is_file():
        raise FileNotFoundError(f"FASTA file does not exist: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"FASTA file is empty: {path}")
    identifiers = []
    seen = set()
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.startswith(">"):
                continue
            identifier = line[1:].strip().split()[0] if line[1:].strip() else ""
            if not identifier:
                raise ValueError(f"Empty FASTA identifier at line {line_number}: {path}")
            if identifier in seen:
                raise ValueError(f"Duplicate FASTA identifier {identifier}: {path}")
            seen.add(identifier)
            identifiers.append(identifier)
    if not identifiers:
        raise ValueError(f"FASTA contains no records: {path}")
    return identifiers


def load_clusters(path: Path):
    if not path.is_file():
        raise FileNotFoundError(f"MMseqs2 cluster table does not exist: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"MMseqs2 cluster table is empty: {path}")
    rows = []
    member_to_representative = {}
    with path.open(encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, 1):
            line = raw_line.rstrip("\r\n")
            if not line:
                continue
            fields = line.split("\t")
            if len(fields) != 2 or not all(fields):
                raise ValueError(
                    f"Malformed MMseqs2 cluster row at line {line_number}: {path}"
                )
            representative, member = fields
            if member in member_to_representative:
                raise ValueError(f"MMseqs2 cluster member appears more than once: {member}")
            member_to_representative[member] = representative
            rows.append((representative, member))
    if not rows:
        raise ValueError(f"MMseqs2 cluster table contains no rows: {path}")
    return rows, member_to_representative


def atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    shutil.copyfile(source, temporary)
    temporary.replace(destination)


def write_cluster_table(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(("representative_id", "member_id"))
        writer.writerows(rows)
    temporary.replace(path)


def write_summary(path: Path, input_count: int, representative_ids, rows) -> None:
    cluster_sizes = Counter(representative for representative, _ in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(("metric", "value"))
        writer.writerow(("input_filtered_virus_sequences", input_count))
        writer.writerow(("votu_representative_sequences", len(representative_ids)))
        writer.writerow(("cluster_table_rows", len(rows)))
        writer.writerow(("singleton_votus", sum(size == 1 for size in cluster_sizes.values())))
        writer.writerow(("largest_cluster_size", max(cluster_sizes.values())))
    temporary.replace(path)


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="Validate MMseqs2 vOTU clusters and publish canonical outputs."
    )
    parser.add_argument("--input-fasta", required=True, type=Path)
    parser.add_argument("--representative-fasta", required=True, type=Path)
    parser.add_argument("--cluster-tsv", required=True, type=Path)
    parser.add_argument("--output-fasta", required=True, type=Path)
    parser.add_argument("--output-clusters", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    input_ids = fasta_identifiers(args.input_fasta)
    representative_ids = fasta_identifiers(args.representative_fasta)
    rows, member_to_representative = load_clusters(args.cluster_tsv)
    input_set = set(input_ids)
    representative_set = set(representative_ids)
    member_set = set(member_to_representative)
    cluster_representatives = {representative for representative, _ in rows}

    missing_members = sorted(input_set - member_set)
    unexpected_members = sorted(member_set - input_set)
    missing_representatives = sorted(cluster_representatives - representative_set)
    unexpected_representatives = sorted(representative_set - cluster_representatives)
    if missing_members or unexpected_members:
        raise RuntimeError(
            "MMseqs2 cluster membership does not match the filtered input FASTA. "
            f"Missing members: {missing_members[:10]}; "
            f"unexpected members: {unexpected_members[:10]}"
        )
    if missing_representatives or unexpected_representatives:
        raise RuntimeError(
            "MMseqs2 representative FASTA and cluster table disagree. "
            f"Missing representatives: {missing_representatives[:10]}; "
            f"unexpected representatives: {unexpected_representatives[:10]}"
        )

    atomic_copy(args.representative_fasta, args.output_fasta)
    write_cluster_table(args.output_clusters, rows)
    write_summary(args.summary, len(input_ids), representative_ids, rows)
    print("Canonical vOTU outputs completed.")
    print(f"Filtered virus sequences: {len(input_ids)}")
    print(f"vOTU representative sequences: {len(representative_ids)}")
    print(f"Canonical vOTU FASTA: {args.output_fasta}")
    print(f"Canonical cluster table: {args.output_clusters}")
    print(f"Clustering summary: {args.summary}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
