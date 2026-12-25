#!/usr/bin/env python3
"""Integrate taxonomy evidence into canonical MetaVirome vOTU assignments."""

import argparse
import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
import sys


RANKS = ("realm", "kingdom", "phylum", "class", "order", "family", "genus", "species")
FULL_ICTV_RANKS = (
    "realm", "subrealm", "kingdom", "subkingdom", "phylum", "subphylum",
    "class", "subclass", "order", "suborder", "family", "subfamily",
    "genus", "subgenus", "species",
)
SOURCES = ("refseq", "vog", "vcontact2", "genomad")
UNCLASSIFIED = ("NA",) * len(RANKS)


@dataclass(frozen=True)
class Evidence:
    source: str
    taxonomy: tuple
    support: str

    @property
    def depth(self) -> int:
        resolved = [index for index, value in enumerate(self.taxonomy) if value != "NA"]
        return max(resolved) if resolved else -1


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=("integrated", "genomad"), required=True)
    parser.add_argument("--input-votus", required=True, type=Path)
    parser.add_argument("--genomad-taxonomy", required=True, type=Path)
    parser.add_argument("--genomad-full-ictv-lineage", action="store_true")
    parser.add_argument("--protein-map", type=Path)
    parser.add_argument("--diamond-tsv", type=Path)
    parser.add_argument("--refseq-tax-map", type=Path)
    parser.add_argument("--hmm-tblout", type=Path)
    parser.add_argument("--vog-marker-table", type=Path)
    parser.add_argument("--vcontact-overview", type=Path)
    parser.add_argument("--imgvr-map", type=Path)
    parser.add_argument("--refseq-min-protein-fraction", type=float, default=0.30)
    parser.add_argument("--refseq-min-consensus", type=float, default=0.50)
    parser.add_argument("--vog-hit-evalue", type=float, default=1e-5)
    parser.add_argument("--vog-min-bitscore", type=float, default=40.0)
    parser.add_argument("--vcontact-min-confidence", type=float, default=0.90)
    parser.add_argument(
        "--evidence-priority", default="refseq,vog,vcontact2,genomad"
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--evidence-output", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    return parser.parse_args()


def read_fasta_ids(path: Path):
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
                raise ValueError(f"Duplicate vOTU identifier: {identifier}")
            seen.add(identifier)
            identifiers.append(identifier)
    if not identifiers:
        raise ValueError(f"Input vOTU FASTA contains no records: {path}")
    return identifiers


def normalize_taxonomy(value: str) -> tuple:
    text = str(value or "").strip()
    if not text or text.lower() in {"na", "none", "unclassified"}:
        return UNCLASSIFIED
    fields = [item.strip() for item in text.split(";")]
    while fields and fields[-1] == "":
        fields.pop()
    if fields and fields[0].lower() in {"virus", "viruses"}:
        fields.pop(0)
    if len(fields) > len(RANKS):
        raise ValueError(
            "A taxonomy lineage contains more than eight canonical ICTV ranks"
        )
    normalized = [
        "NA" if not item or item.lower() in {"na", "none", "unclassified"} else item
        for item in fields
    ]
    normalized.extend(["NA"] * (len(RANKS) - len(normalized)))
    return tuple(normalized)


def normalize_genomad_taxonomy(value: str, full_ictv_lineage: bool) -> tuple:
    """Convert standard or full geNomad lineages to eight major ICTV ranks."""
    if not full_ictv_lineage:
        return normalize_taxonomy(value)
    text = str(value or "").strip()
    if not text or text.lower() in {"na", "none", "unclassified"}:
        return UNCLASSIFIED
    fields = [item.strip() for item in text.split(";")]
    if fields and fields[0].lower() in {"virus", "viruses"}:
        fields.pop(0)
    if len(fields) > len(FULL_ICTV_RANKS):
        raise ValueError(
            "A geNomad full ICTV lineage contains more fields than expected"
        )
    fields.extend([""] * (len(FULL_ICTV_RANKS) - len(fields)))
    by_rank = dict(zip(FULL_ICTV_RANKS, fields))
    return tuple(
        "NA"
        if not by_rank[rank]
        or by_rank[rank].lower() in {"na", "none", "unclassified"}
        else by_rank[rank]
        for rank in RANKS
    )


def taxonomy_text(taxonomy) -> str:
    return ";".join(taxonomy)


def parse_priority(value: str):
    items = [item.strip().lower() for item in value.split(",") if item.strip()]
    if len(items) != len(SOURCES) or set(items) != set(SOURCES):
        raise ValueError(
            "evidence priority must contain refseq,vog,vcontact2,genomad exactly once"
        )
    return {source: index for index, source in enumerate(items)}


def parse_genomad(path: Path, valid_ids, full_ictv_lineage=False) -> dict:
    output = {}
    seen = set()
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if reader.fieldnames is None:
            raise ValueError(f"geNomad taxonomy table has no header: {path}")
        id_column = next(
            (name for name in ("seq_name", "contig_id", "sequence") if name in reader.fieldnames),
            None,
        )
        tax_column = next(
            (name for name in ("lineage", "taxonomy") if name in reader.fieldnames),
            None,
        )
        if id_column is None or tax_column is None:
            raise ValueError(
                "geNomad taxonomy table must contain seq_name/contig_id and lineage/taxonomy; "
                f"found: {', '.join(reader.fieldnames)}"
            )
        for row_number, row in enumerate(reader, 2):
            identifier = str(row[id_column]).strip()
            if identifier in seen:
                raise ValueError(f"Duplicate geNomad taxonomy ID: {identifier}")
            if identifier not in valid_ids:
                raise ValueError(
                    f"geNomad taxonomy ID is absent from input vOTUs at row {row_number}: "
                    f"{identifier}"
                )
            seen.add(identifier)
            taxonomy = normalize_genomad_taxonomy(
                row[tax_column], full_ictv_lineage
            )
            if taxonomy != UNCLASSIFIED:
                output[identifier] = Evidence("genomad", taxonomy, "geNomad annotate")
    missing = set(valid_ids) - seen
    if missing:
        raise ValueError(
            "geNomad taxonomy output is missing input vOTU IDs: "
            + ", ".join(sorted(missing)[:10])
            + (" ..." if len(missing) > 10 else "")
        )
    return output


def read_protein_map(path: Path):
    protein_to_votu = {}
    protein_counts = Counter()
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or not {"protein_id", "votu_id"}.issubset(reader.fieldnames):
            raise ValueError("MetaVirome protein map requires protein_id and votu_id columns")
        for row in reader:
            protein = str(row["protein_id"]).strip()
            votu = str(row["votu_id"]).strip()
            if protein in protein_to_votu:
                raise ValueError(f"Duplicate protein-map identifier: {protein}")
            protein_to_votu[protein] = votu
            protein_counts[votu] += 1
    return protein_to_votu, protein_counts


def read_refseq_map(path: Path):
    mapping = {}
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.rstrip("\r\n").split("\t", 1)
            if len(fields) != 2:
                raise ValueError(f"Invalid RefSeq taxonomy row {line_number}: {path}")
            taxonomy = normalize_taxonomy(fields[1])
            if taxonomy != UNCLASSIFIED:
                mapping[fields[0]] = taxonomy
    return mapping


def refseq_evidence(diamond_path, tax_map_path, protein_to_votu, protein_counts,
                    min_fraction, min_consensus):
    reference_taxonomy = read_refseq_map(tax_map_path)
    best_hits = {}
    with diamond_path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) < 3:
                raise ValueError(f"Invalid DIAMOND row {line_number}: {diamond_path}")
            protein, target, score_text = fields[0], fields[1], fields[2]
            if protein not in protein_to_votu or target not in reference_taxonomy:
                continue
            score = float(score_text)
            previous = best_hits.get(protein)
            if previous is None or score > previous[1]:
                best_hits[protein] = (target, score)

    by_votu = defaultdict(list)
    for protein, (target, _) in best_hits.items():
        by_votu[protein_to_votu[protein]].append(reference_taxonomy[target])
    output = {}
    for votu, taxonomies in by_votu.items():
        total = protein_counts[votu]
        hit_fraction = len(taxonomies) / total if total else 0.0
        if hit_fraction < min_fraction:
            continue
        counts = Counter(taxonomies)
        top_count = max(counts.values())
        winners = [taxonomy for taxonomy, count in counts.items() if count == top_count]
        consensus = top_count / len(taxonomies)
        if len(winners) == 1 and consensus >= min_consensus:
            output[votu] = Evidence(
                "refseq",
                winners[0],
                f"protein_hits={len(taxonomies)}/{total};lineage_consensus={consensus:.4f}",
            )
    return output


def read_vog_map(path: Path):
    mapping = {}
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) < 3:
                raise ValueError(f"Invalid marker VOG row {line_number}: {path}")
            taxonomy = normalize_taxonomy(fields[2])
            if taxonomy != UNCLASSIFIED:
                mapping[fields[0]] = taxonomy
    return mapping


def vog_evidence(hmm_path, marker_path, protein_to_votu, max_evalue, min_bitscore):
    vog_taxonomy = read_vog_map(marker_path)
    best_hits = {}
    with hmm_path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.split()
            if len(fields) < 6:
                raise ValueError(f"Invalid HMMER tblout row {line_number}: {hmm_path}")
            protein, marker = fields[0], fields[2]
            evalue, bitscore = float(fields[4]), float(fields[5])
            if (
                protein not in protein_to_votu
                or marker not in vog_taxonomy
                or evalue > max_evalue
                or bitscore < min_bitscore
            ):
                continue
            previous = best_hits.get(protein)
            if previous is None or bitscore > previous[1] or (
                bitscore == previous[1] and evalue < previous[2]
            ):
                best_hits[protein] = (marker, bitscore, evalue)

    by_votu = defaultdict(list)
    for protein, (marker, _, _) in best_hits.items():
        by_votu[protein_to_votu[protein]].append(vog_taxonomy[marker])
    output = {}
    for votu, taxonomies in by_votu.items():
        counts = Counter(taxonomies)
        top_count = max(counts.values())
        winners = [taxonomy for taxonomy, count in counts.items() if count == top_count]
        if len(winners) == 1:
            output[votu] = Evidence(
                "vog", winners[0],
                f"marker_hits={len(taxonomies)};plurality_fraction={top_count / len(taxonomies):.4f}",
            )
    return output


def read_reference_taxonomy(path: Path):
    output = {}
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"IMG/VR reference map has no header: {path}")
        genome_column = "contig_id" if "contig_id" in reader.fieldnames else reader.fieldnames[1]
        taxonomy_column = "keywords" if "keywords" in reader.fieldnames else reader.fieldnames[2]
        for row in reader:
            genome = str(row[genome_column]).strip()
            taxonomy = normalize_taxonomy(row[taxonomy_column])
            if genome and taxonomy != UNCLASSIFIED:
                if genome in output and output[genome] != taxonomy:
                    raise ValueError(f"Conflicting IMG/VR taxonomy for genome: {genome}")
                output[genome] = taxonomy
    return output


def resolve_column(header, candidates, fallback):
    normalized = {name.strip().lower().replace(" ", "_"): index for index, name in enumerate(header)}
    for candidate in candidates:
        if candidate in normalized:
            return normalized[candidate]
    if fallback >= len(header):
        raise ValueError("vContact2 overview does not contain the expected columns")
    return fallback


def vcontact_evidence(overview_path, reference_map_path, votu_ids, min_confidence):
    reference_taxonomy = read_reference_taxonomy(reference_map_path)
    overlap = set(votu_ids) & set(reference_taxonomy)
    if overlap:
        raise ValueError(
            "Input vOTU IDs collide with IMG/VR reference IDs: " + ", ".join(sorted(overlap)[:10])
        )
    clusters = defaultdict(set)
    with overview_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header is None:
            raise ValueError(f"vContact2 overview is empty: {overview_path}")
        genome_index = resolve_column(header, ("genome", "contig_id", "name"), 0)
        cluster_index = resolve_column(header, ("vc", "viral_cluster"), 3)
        confidence_index = resolve_column(
            header,
            ("genus_confidence_score", "confidence_score", "genus_confidence"),
            9,
        )
        for row in reader:
            if len(row) <= max(genome_index, cluster_index, confidence_index):
                continue
            genome, cluster, confidence_text = (
                row[genome_index].strip(), row[cluster_index].strip(), row[confidence_index].strip()
            )
            if not genome or not cluster or not confidence_text:
                continue
            try:
                confidence = float(confidence_text)
            except ValueError:
                continue
            if confidence >= min_confidence:
                clusters[cluster].add(genome)

    assignments = {}
    votu_set = set(votu_ids)
    for cluster, members in clusters.items():
        reference_taxa = {reference_taxonomy[item] for item in members if item in reference_taxonomy}
        if len(reference_taxa) != 1:
            continue
        taxonomy = next(iter(reference_taxa))
        reference_count = sum(item in reference_taxonomy for item in members)
        for votu in members & votu_set:
            assignment = Evidence(
                "vcontact2", taxonomy,
                f"viral_cluster={cluster};consistent_references={reference_count}",
            )
            if votu in assignments and assignments[votu].taxonomy != taxonomy:
                raise ValueError(
                    f"vContact2 assigned conflicting reference lineages to vOTU: {votu}"
                )
            assignments[votu] = assignment
    return assignments


def write_results(votu_ids, evidence_by_source, priority, output, evidence_output, summary):
    output.parent.mkdir(parents=True, exist_ok=True)
    evidence_output.parent.mkdir(parents=True, exist_ok=True)
    summary.parent.mkdir(parents=True, exist_ok=True)
    selected_sources = Counter()
    assigned_ranks = Counter()
    assigned_count = 0

    with evidence_output.open("w", encoding="utf-8", newline="") as evidence_handle:
        evidence_writer = csv.writer(evidence_handle, delimiter="\t", lineterminator="\n")
        evidence_writer.writerow(("votu_id", "evidence_source", "taxonomy", "assigned_rank", "support"))
        for votu in votu_ids:
            for source in SOURCES:
                evidence = evidence_by_source.get(source, {}).get(votu)
                if evidence is not None:
                    evidence_writer.writerow(
                        (votu, source, taxonomy_text(evidence.taxonomy), RANKS[evidence.depth], evidence.support)
                    )

    with output.open("w", encoding="utf-8", newline="") as output_handle:
        writer = csv.writer(output_handle, delimiter="\t", lineterminator="\n")
        writer.writerow(
            ("votu_id", *RANKS, "taxonomy", "assigned_rank", "evidence_source", "evidence_support", "status")
        )
        for votu in votu_ids:
            candidates = [mapping[votu] for mapping in evidence_by_source.values() if votu in mapping]
            if candidates:
                selected = min(candidates, key=lambda item: (-item.depth, priority[item.source]))
                taxonomy = selected.taxonomy
                assigned_rank = RANKS[selected.depth]
                status = "Classified"
                assigned_count += 1
                selected_sources[selected.source] += 1
                assigned_ranks[assigned_rank] += 1
                source = selected.source
                support = selected.support
            else:
                taxonomy = UNCLASSIFIED
                assigned_rank = "Unclassified"
                status = "Unclassified"
                source = "none"
                support = "none"
            writer.writerow(
                (votu, *taxonomy, taxonomy_text(taxonomy), assigned_rank, source, support, status)
            )

    with summary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(("category", "name", "count"))
        writer.writerow(("overall", "input_votus", len(votu_ids)))
        writer.writerow(("overall", "classified_votus", assigned_count))
        writer.writerow(("overall", "unclassified_votus", len(votu_ids) - assigned_count))
        for source in SOURCES:
            writer.writerow(("evidence_available", source, len(evidence_by_source.get(source, {}))))
        for source, count in sorted(selected_sources.items()):
            writer.writerow(("selected_evidence", source, count))
        for rank, count in sorted(assigned_ranks.items(), key=lambda item: RANKS.index(item[0])):
            writer.writerow(("assigned_rank", rank, count))


def main() -> int:
    args = parse_arguments()
    votu_ids = read_fasta_ids(args.input_votus)
    votu_set = set(votu_ids)
    priority = parse_priority(args.evidence_priority)
    evidence = {
        "genomad": parse_genomad(
            args.genomad_taxonomy,
            votu_set,
            full_ictv_lineage=args.genomad_full_ictv_lineage,
        )
    }

    if args.method == "integrated":
        required = (
            args.protein_map, args.diamond_tsv, args.refseq_tax_map,
            args.hmm_tblout, args.vog_marker_table,
            args.vcontact_overview, args.imgvr_map,
        )
        if any(path is None for path in required):
            raise ValueError("Integrated mode requires every protein and network evidence input")
        for path in required:
            if not path.is_file():
                raise FileNotFoundError(f"Required evidence input is missing: {path}")
        protein_to_votu, protein_counts = read_protein_map(args.protein_map)
        unknown_votus = set(protein_counts) - votu_set
        if unknown_votus:
            raise ValueError(
                "Protein map contains IDs absent from input vOTUs: "
                + ", ".join(sorted(unknown_votus)[:10])
            )
        evidence["refseq"] = refseq_evidence(
            args.diamond_tsv, args.refseq_tax_map, protein_to_votu, protein_counts,
            args.refseq_min_protein_fraction, args.refseq_min_consensus,
        )
        evidence["vog"] = vog_evidence(
            args.hmm_tblout, args.vog_marker_table, protein_to_votu,
            args.vog_hit_evalue, args.vog_min_bitscore,
        )
        evidence["vcontact2"] = vcontact_evidence(
            args.vcontact_overview, args.imgvr_map, votu_ids,
            args.vcontact_min_confidence,
        )

    write_results(
        votu_ids, evidence, priority, args.output, args.evidence_output, args.summary
    )
    print(f"Input vOTUs: {len(votu_ids)}")
    print(f"Canonical taxonomy: {args.output}")
    print(f"Evidence audit table: {args.evidence_output}")
    print(f"Taxonomy summary: {args.summary}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
