#!/usr/bin/env python3
"""Map AntiDefenseFinder output back to original vOTU identifiers."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import re
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


def read_tsv(path: Path, required: Sequence[str]) -> Tuple[List[str], List[dict]]:
    if not path.is_file():
        raise FileNotFoundError(f"Required AntiDefenseFinder output is missing: {path}")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        fields = list(reader.fieldnames or [])
        missing = sorted(set(required) - set(fields))
        if missing:
            raise ValueError(f"{path} is missing required columns: {', '.join(missing)}")
        rows = list(reader)
    if any(None in row or any(value is None for value in row.values()) for row in rows):
        raise ValueError(f"Malformed TSV row in {path}")
    return fields, rows


def write_tsv(path: Path, fields: Sequence[str], rows: Iterable[Mapping[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(fields),
            delimiter="\t",
            lineterminator="\n",
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)


def merge_fields(prefix: Sequence[str], source: Sequence[str]) -> Tuple[str, ...]:
    """Return an ordered field list without duplicate column names."""
    return tuple(dict.fromkeys((*prefix, *source)))


def parse_predicted_proteins(
    protein_fasta: Path, votus: Mapping[str, Mapping[str, str]]
) -> Tuple[Dict[str, dict], Counter]:
    if not protein_fasta.is_file():
        raise FileNotFoundError(
            f"DefenseFinder nucleotide protein output is missing: {protein_fasta}"
        )
    proteins: Dict[str, dict] = {}
    counts = Counter()
    with protein_fasta.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.startswith(">"):
                continue
            parts = line[1:].strip().split("#")
            if len(parts) < 4:
                raise ValueError(f"Unexpected Pyrodigal protein header: {line.strip()}")
            protein_id = parts[0].strip().split()[0]
            try:
                safe_id, gene_number = protein_id.rsplit("_", 1)
                begin, end, strand = map(int, (parts[1], parts[2], parts[3]))
            except ValueError as error:
                raise ValueError(
                    f"Unexpected Pyrodigal protein header: {line.strip()}"
                ) from error
            if safe_id not in votus or not gene_number.isdigit():
                raise ValueError(f"Protein cannot be mapped to an input vOTU: {protein_id}")
            if protein_id in proteins:
                raise ValueError(f"Duplicate predicted protein ID: {protein_id}")
            length = int(votus[safe_id]["length_bp"])
            if not (1 <= begin <= end <= length) or strand not in (-1, 1):
                raise ValueError(f"Invalid protein coordinates: {protein_id}")
            proteins[protein_id] = {
                "protein_id": protein_id,
                "safe_id": safe_id,
                "vOTU_id": votus[safe_id]["vOTU_id"],
                "start_bp": begin,
                "end_bp": end,
                "strand": strand,
            }
            counts[safe_id] += 1
    return proteins, counts


def summarize(
    id_map: Path,
    result_dir: Path,
    output_dir: Path,
    prefix: str,
) -> Dict[str, int]:
    _, map_rows = read_tsv(id_map, ("safe_id", "vOTU_id", "length_bp"))
    votus = {row["safe_id"]: row for row in map_rows}
    if len(votus) != len(map_rows):
        raise ValueError("The vOTU ID map contains duplicate safe IDs")

    proteins, protein_counts = parse_predicted_proteins(
        result_dir / f"{prefix}.prt", votus
    )
    write_tsv(
        output_dir / "protein_to_vOTU.tsv",
        ("protein_id", "safe_id", "vOTU_id", "start_bp", "end_bp", "strand"),
        proteins.values(),
    )

    system_fields, systems = read_tsv(
        result_dir / f"{prefix}_defense_finder_systems.tsv",
        ("sys_id", "type", "subtype", "protein_in_syst", "sys_beg", "sys_end"),
    )
    gene_fields, genes = read_tsv(
        result_dir / f"{prefix}_defense_finder_genes.tsv", ("sys_id", "hit_id")
    )
    hmmer_fields, hmmer = read_tsv(
        result_dir / f"{prefix}_defense_finder_hmmer.tsv", ("hit_id", "gene_name")
    )

    system_counts = Counter()
    gene_hits = defaultdict(set)
    hmm_hits = defaultdict(set)
    detected_types = defaultdict(set)
    system_members: Dict[str, set] = {}
    type_stats = defaultdict(lambda: {"systems": 0, "votus": set(), "proteins": set()})
    mapped_systems = []
    for row in systems:
        activity = row.get("activity", "").strip().lower()
        if activity and activity != "antidefense":
            raise ValueError(f"Unexpected non-antidefense system: {row['sys_id']}")
        members = [
            item for item in re.split(r"[,;\s]+", row["protein_in_syst"].strip()) if item
        ]
        if not members or any(member not in proteins for member in members):
            raise ValueError(f"System contains unknown proteins: {row['sys_id']}")
        replicons = {proteins[member]["safe_id"] for member in members}
        if len(replicons) != 1:
            raise ValueError(f"System spans multiple vOTUs: {row['sys_id']}")
        if row["sys_id"] in system_members:
            raise ValueError(f"Duplicate system ID: {row['sys_id']}")
        if row["sys_beg"] not in members or row["sys_end"] not in members:
            raise ValueError(f"Invalid system boundary: {row['sys_id']}")
        safe_id = next(iter(replicons))
        member_set = set(members)
        system_members[row["sys_id"]] = member_set
        mapped_systems.append(
            {
                **row,
                "vOTU_id": votus[safe_id]["vOTU_id"],
                "start_bp": min(proteins[item]["start_bp"] for item in members),
                "end_bp": max(proteins[item]["end_bp"] for item in members),
            }
        )
        system_counts[safe_id] += 1
        gene_hits[safe_id].update(member_set)
        detected_types[safe_id].add(row["type"])
        stats = type_stats[(row["type"], row["subtype"])]
        stats["systems"] += 1
        stats["votus"].add(safe_id)
        stats["proteins"].update(member_set)
    write_tsv(
        output_dir / "antidefense_systems.with_vOTU.tsv",
        merge_fields(("vOTU_id", "start_bp", "end_bp"), system_fields),
        mapped_systems,
    )

    def map_hits(fields: List[str], rows: List[dict], system_gene: bool):
        mapped = []
        for row in rows:
            protein_id = row["hit_id"]
            if protein_id not in proteins:
                raise ValueError(f"Hit contains unknown protein: {protein_id}")
            info = proteins[protein_id]
            if row.get("replicon") and row["replicon"] != info["safe_id"]:
                raise ValueError(f"Hit replicon does not match protein: {protein_id}")
            if system_gene:
                if protein_id not in system_members.get(row["sys_id"], set()):
                    raise ValueError(f"Gene/system membership mismatch: {protein_id}")
                activity = row.get("activity", "").strip().lower()
                if activity and activity != "antidefense":
                    raise ValueError(f"Unexpected non-antidefense gene: {protein_id}")
            else:
                hmm_hits[info["safe_id"]].add(protein_id)
            mapped.append(
                {
                    **row,
                    "vOTU_id": info["vOTU_id"],
                    "start_bp": info["start_bp"],
                    "end_bp": info["end_bp"],
                    "strand": info["strand"],
                }
            )
        return merge_fields(
            ("vOTU_id", "start_bp", "end_bp", "strand"), fields
        ), mapped

    fields, rows = map_hits(gene_fields, genes, True)
    system_gene_ids = set().union(*system_members.values()) if system_members else set()
    if {row["hit_id"] for row in genes} != system_gene_ids:
        raise ValueError("AntiDefenseFinder systems and genes tables disagree")
    write_tsv(output_dir / "antidefense_genes.with_vOTU.tsv", fields, rows)

    fields, rows = map_hits(hmmer_fields, hmmer, False)
    write_tsv(output_dir / "antidefense_hmmer.with_vOTU.tsv", fields, rows)

    summary = []
    for safe_id, info in votus.items():
        status = (
            "no_predicted_proteins"
            if not protein_counts[safe_id]
            else "system_detected"
            if system_counts[safe_id]
            else "hmm_hits_only"
            if hmm_hits[safe_id]
            else "no_hit"
        )
        summary.append(
            {
                "vOTU_id": info["vOTU_id"],
                "length_bp": info["length_bp"],
                "predicted_proteins": protein_counts[safe_id],
                "antidefense_systems": system_counts[safe_id],
                "antidefense_genes": len(gene_hits[safe_id]),
                "hmm_hit_proteins": len(hmm_hits[safe_id]),
                "antidefense_types": ",".join(sorted(detected_types[safe_id])),
                "status": status,
            }
        )
    summary_fields = (
        "vOTU_id",
        "length_bp",
        "predicted_proteins",
        "antidefense_systems",
        "antidefense_genes",
        "hmm_hit_proteins",
        "antidefense_types",
        "status",
    )
    write_tsv(output_dir / "vOTU_antidefense_summary.tsv", summary_fields, summary)
    write_tsv(
        output_dir / "antidefense_type_summary.tsv",
        ("type", "subtype", "systems", "positive_vOTUs", "unique_proteins"),
        (
            {
                "type": kind,
                "subtype": subtype,
                "systems": stats["systems"],
                "positive_vOTUs": len(stats["votus"]),
                "unique_proteins": len(stats["proteins"]),
            }
            for (kind, subtype), stats in sorted(type_stats.items())
        ),
    )
    metrics = {
        "input_vOTUs": len(votus),
        "predicted_proteins": len(proteins),
        "vOTUs_without_predicted_proteins": sum(
            not protein_counts[safe_id] for safe_id in votus
        ),
        "antidefense_systems": len(systems),
        "system_positive_vOTUs": sum(system_counts[safe_id] > 0 for safe_id in votus),
        "system_gene_proteins": len(system_gene_ids),
        "hmm_hit_proteins": len(
            set().union(*hmm_hits.values()) if hmm_hits else set()
        ),
    }
    write_tsv(
        output_dir / "run_summary.tsv",
        ("metric", "value"),
        ({"metric": key, "value": value} for key, value in metrics.items()),
    )
    return metrics


def parse_arguments(argv: Optional[Iterable[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Map AntiDefenseFinder results to original MetaVirome vOTU IDs."
    )
    parser.add_argument("--id-map", required=True, type=Path)
    parser.add_argument("--result-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--prefix", required=True)
    return parser.parse_args(argv)


def main(argv: Optional[Iterable[str]] = None) -> int:
    args = parse_arguments(argv)
    metrics = summarize(args.id_map, args.result_dir, args.output_dir, args.prefix)
    for key, value in metrics.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
