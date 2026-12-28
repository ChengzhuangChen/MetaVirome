#!/usr/bin/env python3
"""Build analysis, CheckV, and per-genome catalogs from vRhyme output."""

import argparse
import csv
from pathlib import Path
import re
import sys


FASTA_SUFFIXES = (".fa", ".fna", ".fasta")


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="Link vRhyme bins, retain unbinned viruses, and publish a genome catalog."
    )
    parser.add_argument("--input-fasta", required=True, type=Path)
    parser.add_argument("--bins-dir", required=True, type=Path)
    parser.add_argument("--prefix-template", required=True)
    parser.add_argument("--linker-length", type=int, default=10)
    parser.add_argument("--checkv-linker-length", type=int, default=1500)
    parser.add_argument("--output-fasta", required=True, type=Path)
    parser.add_argument("--checkv-output-fasta", required=True, type=Path)
    parser.add_argument("--output-genomes-dir", required=True, type=Path)
    parser.add_argument("--output-membership", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    return parser.parse_args()


def read_fasta(path: Path):
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"FASTA is missing or empty: {path}")
    records = []
    identifier = None
    sequence = []
    seen = set()
    with path.open(encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line:
                continue
            if line.startswith(">"):
                if identifier is not None:
                    records.append((identifier, "".join(sequence).upper()))
                identifier = line[1:].split(maxsplit=1)[0]
                if not identifier:
                    raise ValueError(f"Empty FASTA identifier at line {line_number}: {path}")
                if identifier in seen:
                    raise ValueError(f"Duplicate FASTA identifier {identifier!r}: {path}")
                seen.add(identifier)
                sequence = []
            else:
                if identifier is None:
                    raise ValueError(f"Sequence data before the first header at line {line_number}: {path}")
                sequence.append(line)
    if identifier is not None:
        records.append((identifier, "".join(sequence).upper()))
    if not records or any(not sequence for _, sequence in records):
        raise ValueError(f"FASTA contains no records or an empty sequence: {path}")
    return records


def original_identifier(identifier: str, prefix_template: str) -> str:
    before, after = prefix_template.split("#", 1)
    pattern = rf"^{re.escape(before)}[0-9]+{re.escape(after)}"
    return re.sub(pattern, "", identifier, count=1)


def write_fasta_record(handle, identifier: str, sequence: str) -> None:
    handle.write(f">{identifier}\n")
    for start in range(0, len(sequence), 80):
        handle.write(sequence[start:start + 80] + "\n")


def main() -> int:
    args = parse_arguments()
    if args.linker_length < 1:
        raise ValueError("linker-length must be positive")
    if args.checkv_linker_length < 1:
        raise ValueError("checkv-linker-length must be positive")
    if args.prefix_template.count("#") != 1:
        raise ValueError("prefix-template must contain exactly one # placeholder")
    if not args.bins_dir.is_dir():
        raise FileNotFoundError(f"vRhyme bins directory is missing: {args.bins_dir}")

    source_records = read_fasta(args.input_fasta)
    source = dict(source_records)
    bin_fastas = sorted(
        item for item in args.bins_dir.iterdir()
        if item.is_file() and item.suffix.lower() in FASTA_SUFFIXES
    )
    binned = set()
    catalog_rows = []
    analysis_records = []
    checkv_records = []
    genome_records = []
    analysis_linker = "N" * args.linker_length
    checkv_linker = "N" * args.checkv_linker_length
    for number, bin_fasta in enumerate(bin_fastas, 1):
        members = []
        sequences = []
        for prefixed_id, sequence in read_fasta(bin_fasta):
            member_id = original_identifier(prefixed_id, args.prefix_template)
            if member_id not in source:
                raise ValueError(
                    f"vRhyme bin member {member_id!r} is absent from the input FASTA"
                )
            if member_id in binned:
                raise ValueError(f"Viral contig appears in more than one vRhyme bin: {member_id}")
            if sequence != source[member_id]:
                raise ValueError(f"vRhyme bin sequence differs from input FASTA: {member_id}")
            binned.add(member_id)
            members.append(member_id)
            sequences.append(sequence)
        if len(members) < 2:
            raise ValueError(f"vRhyme best bin contains fewer than two members: {bin_fasta}")
        genome_id = f"vMAG_{number:06d}"
        analysis_sequence = analysis_linker.join(sequences)
        checkv_sequence = checkv_linker.join(sequences)
        analysis_records.append((genome_id, analysis_sequence))
        checkv_records.append((genome_id, checkv_sequence))
        genome_records.append((genome_id, list(zip(members, sequences))))
        catalog_rows.append(
            (genome_id, "binned_vMAG", bin_fasta.name, len(members), ",".join(members),
             sum(map(len, sequences)), len(analysis_sequence), len(checkv_sequence),
             args.linker_length, args.checkv_linker_length)
        )

    unbinned_records = []
    unbinned_number = 0
    for member_id, sequence in source_records:
        if member_id in binned:
            continue
        unbinned_number += 1
        genome_id = f"Unbinned_{unbinned_number:06d}"
        unbinned_records.append((genome_id, sequence))
        checkv_records.append((genome_id, sequence))
        genome_records.append((genome_id, [(member_id, sequence)]))
        catalog_rows.append(
            (genome_id, "unbinned_single_contig", "", 1, member_id,
             len(sequence), len(sequence), len(sequence), 0, 0)
        )

    if not catalog_rows:
        raise RuntimeError("The viral genome catalog would contain no records")
    for path in (
        args.output_fasta, args.checkv_output_fasta, args.output_membership, args.summary,
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
    if args.output_genomes_dir.exists():
        raise FileExistsError(f"Per-genome catalog directory already exists: {args.output_genomes_dir}")
    args.output_genomes_dir.mkdir(parents=True)
    fasta_tmp = args.output_fasta.with_suffix(args.output_fasta.suffix + ".tmp")
    with fasta_tmp.open("w", encoding="utf-8") as handle:
        for identifier, sequence in analysis_records + unbinned_records:
            write_fasta_record(handle, identifier, sequence)
    fasta_tmp.replace(args.output_fasta)

    checkv_tmp = args.checkv_output_fasta.with_suffix(args.checkv_output_fasta.suffix + ".tmp")
    with checkv_tmp.open("w", encoding="utf-8") as handle:
        for identifier, sequence in checkv_records:
            write_fasta_record(handle, identifier, sequence)
    checkv_tmp.replace(args.checkv_output_fasta)

    for genome_id, records in genome_records:
        genome_path = args.output_genomes_dir / f"{genome_id}.fasta"
        with genome_path.open("w", encoding="utf-8") as handle:
            for identifier, sequence in records:
                write_fasta_record(handle, identifier, sequence)

    membership_tmp = args.output_membership.with_suffix(args.output_membership.suffix + ".tmp")
    with membership_tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow((
            "genome_id", "genome_type", "source_bin", "member_count", "member_ids",
            "sequence_length_without_linkers", "analysis_sequence_length",
            "checkv_sequence_length", "analysis_linker_length", "checkv_linker_length",
        ))
        writer.writerows(catalog_rows)
    membership_tmp.replace(args.output_membership)

    summary_tmp = args.summary.with_suffix(args.summary.suffix + ".tmp")
    summary_tmp.write_text(
        "metric\tvalue\n"
        f"input_viral_contigs\t{len(source_records)}\n"
        f"binned_vmag_genomes\t{len(analysis_records)}\n"
        f"binned_viral_contigs\t{len(binned)}\n"
        f"unbinned_single_contig_genomes\t{len(unbinned_records)}\n"
        f"catalog_genomes\t{len(catalog_rows)}\n"
        f"analysis_linker_length\t{args.linker_length}\n"
        f"checkv_linker_length\t{args.checkv_linker_length}\n",
        encoding="utf-8",
    )
    summary_tmp.replace(args.summary)
    print(f"Input viral contigs: {len(source_records)}")
    print(f"Linked vMAGs: {len(analysis_records)}")
    print(f"Unbinned viral genomes: {len(unbinned_records)}")
    print(f"Viral genome catalog: {args.output_fasta}")
    print(f"CheckV-linked genome catalog: {args.checkv_output_fasta}")
    print(f"Per-genome catalog directory: {args.output_genomes_dir}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
