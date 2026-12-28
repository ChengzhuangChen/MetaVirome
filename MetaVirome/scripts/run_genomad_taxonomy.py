#!/usr/bin/env python3
"""Run current geNomad taxonomy annotation and publish stable MetaVirome inputs."""

import argparse
import csv
from pathlib import Path
import shutil
import subprocess
import sys


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--tool-output", required=True, type=Path)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--threads", required=True, type=int)
    parser.add_argument("--splits", type=int, default=0)
    parser.add_argument("--sensitivity", type=float, default=4.2)
    parser.add_argument("--evalue", type=float, default=1e-3)
    parser.add_argument("--lenient-taxonomy", action="store_true")
    parser.add_argument("--full-ictv-lineage", action="store_true")
    parser.add_argument("--use-minimal-db", action="store_true")
    parser.add_argument("--cleanup", action="store_true")
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--taxonomy-copy", required=True, type=Path)
    parser.add_argument("--protein-copy", required=True, type=Path)
    parser.add_argument("--protein-map", required=True, type=Path)
    return parser.parse_args()


def require_executable(name: str) -> None:
    if shutil.which(name) is None:
        raise FileNotFoundError(f"Required executable is not available: {name}")


def fasta_ids(path: Path):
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
                raise ValueError(f"Duplicate FASTA identifier: {identifier}")
            seen.add(identifier)
            identifiers.append(identifier)
    if not identifiers:
        raise ValueError(f"Input FASTA contains no records: {path}")
    return identifiers


def protein_ids(path: Path):
    identifiers = []
    seen = set()
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.startswith(">"):
                continue
            identifier = line[1:].strip().split()[0] if line[1:].strip() else ""
            if not identifier:
                raise ValueError(f"Empty protein FASTA identifier at line {line_number}")
            if identifier in seen:
                raise ValueError(f"Duplicate predicted protein identifier: {identifier}")
            seen.add(identifier)
            identifiers.append(identifier)
    if not identifiers:
        raise RuntimeError("geNomad annotation produced no predicted proteins")
    return identifiers


def select_output(root: Path, pattern: str, label: str) -> Path:
    candidates = sorted(path for path in root.rglob(pattern) if path.is_file())
    nonempty = [path for path in candidates if path.stat().st_size > 0]
    if len(nonempty) != 1:
        rendered = ", ".join(str(path) for path in nonempty) or "none"
        raise RuntimeError(
            f"Expected exactly one non-empty geNomad {label}; found {len(nonempty)}: "
            f"{rendered}"
        )
    return nonempty[0]


def map_protein_to_votu(protein_id: str, votu_ids) -> str:
    candidate = protein_id
    while candidate:
        if candidate in votu_ids:
            return candidate
        if "_" not in candidate:
            break
        candidate = candidate.rsplit("_", 1)[0]
    raise ValueError(
        f"Cannot map geNomad protein identifier to an input vOTU: {protein_id}"
    )


def main() -> int:
    args = parse_arguments()
    require_executable("genomad")
    if not args.database.is_dir():
        raise FileNotFoundError(f"geNomad database directory is missing: {args.database}")
    votu_ids = fasta_ids(args.input)
    args.tool_output.mkdir(parents=True, exist_ok=True)

    command = [
        "genomad",
        "annotate",
        str(args.input),
        str(args.tool_output),
        str(args.database),
        "--threads",
        str(args.threads),
        "--splits",
        str(args.splits),
        "--sensitivity",
        str(args.sensitivity),
        "--evalue",
        str(args.evalue),
    ]
    if args.lenient_taxonomy:
        command.append("--lenient-taxonomy")
    if args.full_ictv_lineage:
        command.append("--full-ictv-lineage")
    if args.use_minimal_db:
        command.append("--use-minimal-db")
    if args.cleanup:
        command.append("--cleanup")
    if args.restart:
        command.append("--restart")
    if args.quiet:
        command.append("--quiet")

    print("Running current geNomad annotate module.")
    print("Command: " + " ".join(command))
    subprocess.run(command, check=True)

    taxonomy_source = select_output(
        args.tool_output, "*_taxonomy.tsv", "taxonomy table"
    )
    protein_source = select_output(
        args.tool_output, "*_proteins.faa", "predicted protein FASTA"
    )
    args.taxonomy_copy.parent.mkdir(parents=True, exist_ok=True)
    args.protein_copy.parent.mkdir(parents=True, exist_ok=True)
    args.protein_map.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(taxonomy_source, args.taxonomy_copy)
    shutil.copyfile(protein_source, args.protein_copy)

    votu_id_set = set(votu_ids)
    proteins = protein_ids(args.protein_copy)
    with args.protein_map.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("protein_id", "votu_id", "keywords"))
        for protein_id in proteins:
            writer.writerow(
                (protein_id, map_protein_to_votu(protein_id, votu_id_set), "None")
            )

    print(f"Input vOTUs: {len(votu_ids)}")
    print(f"Predicted proteins: {len(proteins)}")
    print(f"Canonical raw taxonomy: {args.taxonomy_copy}")
    print(f"Canonical proteins: {args.protein_copy}")
    print(f"Protein-to-vOTU map: {args.protein_map}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
