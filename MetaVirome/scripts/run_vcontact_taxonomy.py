#!/usr/bin/env python3
"""Build a vContact2 reference network for MetaVirome taxonomy evidence."""

import argparse
import csv
from pathlib import Path
import shutil
import subprocess
import sys


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query-proteins", required=True, type=Path)
    parser.add_argument("--query-map", required=True, type=Path)
    parser.add_argument("--reference-proteins", required=True, type=Path)
    parser.add_argument("--reference-map", required=True, type=Path)
    parser.add_argument("--combined-proteins", required=True, type=Path)
    parser.add_argument("--combined-map", required=True, type=Path)
    parser.add_argument("--cluster-one-jar", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--overview-copy", required=True, type=Path)
    parser.add_argument("--threads", required=True, type=int)
    parser.add_argument(
        "--rel-mode", choices=("Diamond", "BLASTP"), default="Diamond"
    )
    parser.add_argument(
        "--pcs-mode", choices=("MCL", "ClusterONE"), default="MCL"
    )
    parser.add_argument(
        "--vcs-mode", choices=("ClusterONE", "MCL"), default="ClusterONE"
    )
    return parser.parse_args()


def copy_fasta_records(sources, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    record_count = 0
    with destination.open("w", encoding="utf-8") as output:
        for source in sources:
            with source.open(encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    if line.startswith(">"):
                        identifier = line[1:].strip().split()[0]
                        if not identifier:
                            raise ValueError(
                                f"Empty protein identifier at line {line_number}: {source}"
                            )
                        if identifier in seen:
                            raise ValueError(
                                f"Duplicate query/reference protein identifier: {identifier}"
                            )
                        seen.add(identifier)
                        record_count += 1
                    output.write(line)
    if record_count == 0:
        raise ValueError("Combined protein FASTA contains no records")


def read_map(path: Path):
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Protein map has no header: {path}")
        protein_column = "protein_id"
        genome_column = "votu_id" if "votu_id" in reader.fieldnames else "contig_id"
        if protein_column not in reader.fieldnames or genome_column not in reader.fieldnames:
            raise ValueError(
                f"Protein map must contain protein_id and votu_id/contig_id: {path}"
            )
        rows = []
        for row_number, row in enumerate(reader, 2):
            protein_id = str(row.get(protein_column, "")).strip()
            genome_id = str(row.get(genome_column, "")).strip()
            if not protein_id or not genome_id:
                raise ValueError(f"Empty protein or genome ID at row {row_number}: {path}")
            rows.append((protein_id, genome_id, str(row.get("keywords", "None"))))
    return rows


def write_combined_map(query_map: Path, reference_map: Path, output: Path) -> None:
    rows = read_map(query_map) + read_map(reference_map)
    seen = set()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("protein_id", "contig_id", "keywords"))
        for protein_id, genome_id, keywords in rows:
            if protein_id in seen:
                raise ValueError(f"Duplicate protein ID in combined map: {protein_id}")
            seen.add(protein_id)
            writer.writerow((protein_id, genome_id, keywords or "None"))


def main() -> int:
    args = parse_arguments()
    relationship_executable = {
        "Diamond": "diamond", "BLASTP": "blastp"
    }[args.rel_mode]
    required_executables = ["vcontact2", relationship_executable]
    if "MCL" in (args.pcs_mode, args.vcs_mode):
        required_executables.append("mcl")
    if "ClusterONE" in (args.pcs_mode, args.vcs_mode):
        required_executables.append("java")
    for executable in dict.fromkeys(required_executables):
        if shutil.which(executable) is None:
            raise FileNotFoundError(
                f"Required executable is not available for the selected vContact2 modes: {executable}"
            )
    required_paths = [
        args.query_proteins,
        args.query_map,
        args.reference_proteins,
        args.reference_map,
    ]
    uses_cluster_one = "ClusterONE" in (args.pcs_mode, args.vcs_mode)
    if uses_cluster_one:
        if args.cluster_one_jar is None:
            raise ValueError("ClusterONE mode requires --cluster-one-jar")
        required_paths.append(args.cluster_one_jar)
    for path in required_paths:
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Required input is missing or empty: {path}")

    copy_fasta_records(
        (args.query_proteins, args.reference_proteins), args.combined_proteins
    )
    write_combined_map(args.query_map, args.reference_map, args.combined_map)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    command = [
        "vcontact2",
        "--raw-proteins", str(args.combined_proteins),
        "--rel-mode", args.rel_mode,
        "--proteins-fp", str(args.combined_map),
        "--db", "None",
        "--pcs-mode", args.pcs_mode,
        "--vcs-mode", args.vcs_mode,
        "--output-dir", str(args.output_dir),
        "-t", str(args.threads),
    ]
    if uses_cluster_one:
        command.extend(("--c1-bin", str(args.cluster_one_jar)))
    print("Building query/reference gene-sharing network with vContact2.")
    print("Command: " + " ".join(command))
    subprocess.run(command, check=True)

    candidates = sorted(args.output_dir.rglob("genome_by_genome_overview.csv"))
    nonempty = [path for path in candidates if path.stat().st_size > 0]
    if len(nonempty) != 1:
        raise RuntimeError(
            "Expected exactly one non-empty vContact2 genome_by_genome_overview.csv; "
            f"found {len(nonempty)}"
        )
    args.overview_copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(nonempty[0], args.overview_copy)
    print(f"Canonical vContact2 overview: {args.overview_copy}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
