"""MetaVirome host-prediction pipeline for clustered vOTU sequences.

The implementation preserves the core CHERRY concepts while exposing
MetaVirome-owned commands, outputs, logging, and evidence integration.
"""

from dataclasses import dataclass
import logging
import os
from pathlib import Path
from typing import Dict, NamedTuple, Optional, Tuple

from Bio import SeqIO
from Bio.Seq import Seq
from Bio.SeqRecord import SeqRecord
import pandas as pd

from .db import HostDatabase
from .features import (
    build_cherry_kmer_tables,
    build_network_from_aai,
    build_prophage_predictions,
    combine_aai_tables,
    compute_aai,
    find_lca_for_orf,
    find_weighted_lca,
    gtdb_lineage_for_mag,
    lineage_rank_name,
    load_clusters,
    parse_blastn_prophage,
    parse_crispr_blast,
    parse_crt_spacers,
    parse_mag_crispr_hits,
    parse_mag_trna_hits,
    predict_cherry_kmer_hosts,
    reference_cluster_predictions,
    reorganize_cherry_kmer_predictions,
)
from .tools import (
    make_blastdb,
    make_diamond_db,
    parse_gtdbtk,
    run_aragorn,
    run_blastn,
    run_per_mag_prophage_search,
    run_crt,
    run_diamond_blastp,
    run_mcl,
    parallel_prodigal_gv,
    run_prodigal_gv,
    scan_mag_directory,
)


logger = logging.getLogger("host_prediction")


class Genome(NamedTuple):
    """Minimal sequence information used throughout the pipeline."""

    id: str
    length: int
    gene_count: int


@dataclass(frozen=True)
class Evidence:
    """One host candidate from a single evidence source."""

    host: str
    score: float
    ncbi_lineage: str = ""
    gtdb_lineage: str = ""
    mag_id: str = ""


@dataclass
class HostPredictionResult:
    """Canonical host-prediction result for one vOTU."""

    accession: str
    length: int
    host: str = "unclassified"
    host_ncbi_lineage: str = ""
    host_gtdb_lineage: str = ""
    score: float = 0.0
    method: str = "unclassified"
    mag_id: str = ""
    alt_hosts: str = ""


METHOD_PRIORITY = {
    "crispr_mag": 1,
    "prophage": 2,
    "trna_mag": 3,
    "kmer_mag": 4,
    "protein_network": 5,
    "protein_lca": 6,
    "crispr_db": 7,
    "unclassified": 99,
}


DIAMOND_COLUMNS = [
    "qseqid", "sseqid", "pident", "length", "mismatch", "gapopen",
    "qstart", "qend", "sstart", "send", "evalue", "bitscore",
]


def _read_diamond(path: str) -> pd.DataFrame:
    """Read a DIAMOND table while accepting a valid zero-hit result."""
    try:
        return pd.read_csv(path, sep="\t", names=DIAMOND_COLUMNS)
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=DIAMOND_COLUMNS)


def _mapping_lookup(mapping, key, default=None):
    """Look up string-compatible keys without changing their semantics."""
    if key in mapping:
        return mapping[key]
    return mapping.get(str(key), default)


def _lineage_string(value) -> str:
    """Normalize lineage values stored as strings or sequences."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ";".join(str(item) for item in value)
    if pd.isna(value):
        return ""
    return str(value)


def _host_evidence(host, score, genus_to_host_lineage,
                   host_acc_to_ncbi, host_acc_to_gtdb) -> Optional[Evidence]:
    """Resolve a host label to the lineage mappings used by CHERRY databases."""
    if host is None or str(host).strip() == "":
        return None
    host_name = str(host)
    mapped_lineage = _mapping_lookup(genus_to_host_lineage, host_name, "")
    ncbi_lineage = _mapping_lookup(host_acc_to_ncbi, host_name, mapped_lineage)
    gtdb_lineage = _mapping_lookup(host_acc_to_gtdb, host_name, "")
    return Evidence(
        host=host_name,
        score=float(score),
        ncbi_lineage=_lineage_string(ncbi_lineage),
        gtdb_lineage=_lineage_string(gtdb_lineage),
    )


def _reference_protein_counts(reference_faa: str) -> Dict[str, int]:
    """Count reference proteins per genome when RefVirus.csv lacks counts."""
    counts: Dict[str, int] = {}
    for record in SeqIO.parse(reference_faa, "fasta"):
        genome_id = record.id.rsplit("_", 1)[0]
        counts[genome_id] = counts.get(genome_id, 0) + 1
    return counts


def _reference_hosts(ref_info: pd.DataFrame, genus_to_host,
                     genus_to_host_lineage, host_acc_to_ncbi,
                     host_acc_to_gtdb) -> Dict[str, Tuple[str, float, str, str]]:
    """Build known host labels for reference-virus nodes in the AAI network."""
    predictions: Dict[str, Tuple[str, float, str, str]] = {}
    if "Accession" not in ref_info or "Genus" not in ref_info:
        return predictions
    for _, row in ref_info.iterrows():
        genus_name = str(row.get("Genus", "")).strip()
        host = _mapping_lookup(genus_to_host, genus_name)
        evidence = _host_evidence(
            host,
            1.0,
            genus_to_host_lineage,
            host_acc_to_ncbi,
            host_acc_to_gtdb,
        )
        if evidence:
            predictions[str(row["Accession"])] = (
                evidence.host,
                evidence.score,
                evidence.ncbi_lineage,
                evidence.gtdb_lineage,
            )
    return predictions


def _apply_evidence(result: HostPredictionResult, method: str,
                    evidence: Evidence) -> None:
    """Replace the primary result with one fully consistent evidence record."""
    result.host = evidence.host
    result.score = evidence.score
    result.method = method
    result.host_ncbi_lineage = evidence.ncbi_lineage
    result.host_gtdb_lineage = evidence.gtdb_lineage
    result.mag_id = evidence.mag_id


def _mag_evidence(
    mag_id: str,
    score: float,
    gtdb_taxonomy: Optional[pd.DataFrame],
) -> Evidence:
    """Create exact-MAG evidence while keeping taxonomy in its own column."""
    lineage = gtdb_lineage_for_mag(gtdb_taxonomy, mag_id)
    return Evidence(
        host=str(mag_id),
        score=float(score),
        gtdb_lineage=lineage,
        mag_id=str(mag_id),
    )


def run(
    contigs_fa: str,
    db_dir: str,
    out_dir: str = "host_prediction_out",
    threads: int = 8,
    min_len: int = 3000,
    protein_alignment_coverage: float = 50.0,
    aai_threshold: float = 75.0,
    cov_threshold: float = 80.0,
    aai_min_shared_genes: int = 15,
    mcl_inflation: float = 2.0,
    lca_threshold: float = 0.5,
    mag_dir: Optional[str] = None,
    gtdb_file: Optional[str] = None,
    prophage_min_identity: float = 98.0,
    prophage_min_coverage: float = 0.0,
    prophage_min_length: int = 1000,
    mag_crispr_enabled: bool = True,
    mag_crispr_task: str = "blastn",
    mag_crispr_min_identity: float = 90.0,
    mag_crispr_min_coverage: float = 90.0,
    mag_trna_enabled: bool = True,
    mag_trna_min_identity: float = 90.0,
    mag_trna_min_coverage: float = 95.0,
    mag_kmer_enabled: bool = True,
    mag_kmer_protein_coverage: float = 50.0,
    crispr_enabled: bool = True,
    crispr_task: str = "blastn",
    crispr_evalue: float = 1.0,
    crispr_max_targets: int = 25,
    crispr_min_identity: float = 90.0,
    crispr_min_coverage: float = 90.0,
    max_alt_hosts: int = 5,
) -> pd.DataFrame:
    """Run MetaVirome host prediction and return one result per retained vOTU."""
    os.makedirs(out_dir, exist_ok=True)
    db = HostDatabase(db_dir)
    have_mags = mag_dir is not None and os.path.isdir(mag_dir)

    gtdb_taxonomy = None
    mag_fastas: Dict[str, str] = {}
    if have_mags:
        gtdb_taxonomy = parse_gtdbtk(str(gtdb_file))
        mag_fastas = scan_mag_directory(str(mag_dir))
        if not mag_fastas:
            raise ValueError("MAG mode requires at least one MAG FASTA file")
        annotated_mags = set(gtdb_taxonomy["genome_id"].astype(str))
        missing_taxonomy = sorted(set(mag_fastas) - annotated_mags)
        if missing_taxonomy:
            raise ValueError(
                "GTDB-Tk summary is missing supplied MAG IDs: "
                + ", ".join(missing_taxonomy)
            )
        logger.info("Discovered %d MAG FASTA files", len(mag_fastas))

    logger.info("[1/8] Filtering vOTUs at >= %d bp", min_len)
    filtered_fa = os.path.join(out_dir, "filtered_contigs.fa")
    genomes: Dict[str, Genome] = {}
    seen_ids = set()
    input_count = 0
    with open(filtered_fa, "w", encoding="utf-8") as output_handle:
        for record in SeqIO.parse(contigs_fa, "fasta"):
            input_count += 1
            if record.id in seen_ids:
                raise ValueError(f"Duplicate vOTU FASTA identifier: {record.id}")
            seen_ids.add(record.id)
            if len(record.seq) >= min_len:
                SeqIO.write(record, output_handle, "fasta")
                genomes[record.id] = Genome(record.id, len(record.seq), 0)
    if not genomes:
        raise ValueError(f"No vOTU sequences passed the {min_len} bp length filter")
    logger.info("Retained %d of %d input vOTUs", len(genomes), input_count)

    genus_to_host = db.genus_to_host
    genus_to_host_lineage = db.genus_to_host_lineage
    host_acc_to_ncbi = db.host_acc_to_ncbi
    host_acc_to_gtdb = db.host_acc_to_gtdb
    ref_info = db.load_ref_virus_info()

    evidence_by_method: Dict[str, Dict[str, Evidence]] = {
        method: {} for method in METHOD_PRIORITY if method != "unclassified"
    }

    logger.info("[2/8] Predicting viral proteins with Prodigal-gv")
    protein_fa = os.path.join(out_dir, "all_predicted_protein.fa")
    parallel_prodigal_gv(filtered_fa, protein_fa, threads)
    for record in SeqIO.parse(protein_fa, "fasta"):
        genome_id = record.id.rsplit("_", 1)[0]
        if genome_id in genomes:
            genome = genomes[genome_id]
            genomes[genome_id] = Genome(genome.id, genome.length, genome.gene_count + 1)
    protein_count = sum(genome.gene_count for genome in genomes.values())
    logger.info("Prodigal-gv produced %d proteins across retained vOTUs", protein_count)

    if protein_count:
        logger.info("[3/8] Searching proteins against RefVirus.dmnd")
        db_results = os.path.join(out_dir, "db_results.abc")
        run_diamond_blastp(
            protein_fa,
            db.ref_virus_dmnd,
            db_results,
            threads,
            query_cover=protein_alignment_coverage,
            subject_cover=protein_alignment_coverage,
        )

        logger.info("[4/8] Building query/reference AAI network and running MCL")
        query_dmnd = make_diamond_db(protein_fa)
        self_results = os.path.join(out_dir, "self_results.abc")
        run_diamond_blastp(
            protein_fa,
            query_dmnd,
            self_results,
            threads,
            query_cover=protein_alignment_coverage,
            subject_cover=protein_alignment_coverage,
        )

        genome_sizes = {genome_id: genome.gene_count for genome_id, genome in genomes.items()}
        reference_counts = _reference_protein_counts(db.ref_virus_faa)
        if "Accession" in ref_info:
            for _, row in ref_info.iterrows():
                accession = str(row["Accession"])
                try:
                    protein_total = int(row.get("Protein", 0))
                except (TypeError, ValueError):
                    protein_total = 0
                genome_sizes[accession] = protein_total or reference_counts.get(accession, 0)
        genome_sizes.update(
            {key: value for key, value in reference_counts.items() if key not in genome_sizes}
        )

        query_reference_aai = compute_aai(
            db_results, genome_sizes, is_db_results=True
        )
        query_self_aai = compute_aai(self_results, genome_sizes)
        all_aai = combine_aai_tables(
            query_reference_aai,
            query_self_aai,
            db.load_database_aai(),
        )
        edges_df = build_network_from_aai(
            all_aai,
            aai_threshold=aai_threshold,
            cov_threshold=cov_threshold,
            share_threshold=aai_min_shared_genes,
        )
        edges_path = os.path.join(out_dir, "network_edges.abc")
        edges_df.to_csv(edges_path, sep=" ", index=False, header=False)
        clusters_path = os.path.join(out_dir, "clusters.txt")
        if edges_df.empty:
            Path(clusters_path).write_text("", encoding="utf-8")
            logger.info("AAI filters retained no network edges; MCL was skipped")
        else:
            run_mcl(edges_path, clusters_path, inflation=mcl_inflation)
        contig_to_cluster = load_clusters(clusters_path)

        reference_hosts = _reference_hosts(
            ref_info,
            genus_to_host,
            genus_to_host_lineage,
            host_acc_to_ncbi,
            host_acc_to_gtdb,
        )
        logger.info("[5/8] Computing weighted LCA host assignments")
        nodes_df = db.load_ncbi_nodes()
        names_df = db.load_ncbi_names()
        taxid2parent = dict(zip(nodes_df["taxid"], nodes_df["parent"]))
        taxid2rank = dict(zip(nodes_df["taxid"], nodes_df["rank"]))
        taxid2name = dict(zip(names_df["taxid"], names_df["name"]))
        fasta_id_to_taxid = db.load_taxid_map()
        db_hits = _read_diamond(db_results)

        orf_lcas = {}
        for orf_id, group in db_hits.groupby("qseqid"):
            top_bitscore = float(group["bitscore"].max())
            top_hits = group[group["bitscore"] >= 0.9 * top_bitscore]
            lca, score = find_lca_for_orf(
                list(zip(top_hits["sseqid"], top_hits["bitscore"])),
                fasta_id_to_taxid,
                taxid2parent,
            )
            if isinstance(lca, int):
                orf_lcas[str(orf_id)] = (lca, float(score))

        contig_orf_hits: Dict[str, list] = {genome_id: [] for genome_id in genomes}
        for orf_id, assignment in orf_lcas.items():
            genome_id = orf_id.rsplit("_", 1)[0]
            if genome_id in contig_orf_hits:
                contig_orf_hits[genome_id].append(assignment)

        for genome_id, orf_hits in contig_orf_hits.items():
            if not orf_hits:
                continue
            lineage, scores = find_weighted_lca(
                orf_hits, taxid2parent, threshold=lca_threshold
            )
            if not isinstance(lineage, list):
                continue
            genus_name, genus_support = lineage_rank_name(
                lineage, scores, taxid2rank, taxid2name, "genus"
            )
            host = _mapping_lookup(genus_to_host, genus_name) if genus_name else None
            evidence = _host_evidence(
                host,
                genus_support,
                genus_to_host_lineage,
                host_acc_to_ncbi,
                host_acc_to_gtdb,
            )
            if evidence:
                evidence_by_method["protein_lca"][genome_id] = evidence
        logger.info(
            "Weighted LCA assigned %d vOTUs using viral genus names",
            len(evidence_by_method["protein_lca"]),
        )

        classified_query_hosts = {
            contig_id: (
                evidence.host,
                evidence.score,
                evidence.ncbi_lineage,
                evidence.gtdb_lineage,
            )
            for contig_id, evidence in evidence_by_method["protein_lca"].items()
        }
        member_lengths = {
            genome_id: genome.length for genome_id, genome in genomes.items()
        }
        reference_ids = (
            list(ref_info["Accession"].astype(str))
            if "Accession" in ref_info
            else list(reference_hosts)
        )
        propagated = reference_cluster_predictions(
            contig_to_cluster,
            list(genomes),
            classified_query_hosts,
            member_lengths,
            reference_ids=reference_ids,
        )
        for contig_id, values in propagated.items():
            evidence_by_method["protein_network"][contig_id] = Evidence(*values)
        logger.info(
            "Protein network assigned %d vOTUs from reference-free query clusters",
            len(propagated),
        )
    else:
        logger.warning("No proteins were predicted; protein evidence was skipped")

    logger.info("[6/8] Evaluating database CRISPR spacer evidence")
    if crispr_enabled:
        crispr_output = os.path.join(out_dir, "crispr_db_blastn.tsv")
        short_options = crispr_task == "blastn-short"
        run_blastn(
            query=filtered_fa,
            db=db.crispr_db,
            out=crispr_output,
            task=crispr_task,
            evalue=crispr_evalue,
            max_target_seqs=crispr_max_targets,
            threads=threads,
            min_identity=crispr_min_identity,
            include_subject_length=True,
            gap_open=10 if short_options else None,
            penalty=-1 if short_options else None,
            gap_extend=2 if short_options else None,
            word_size=7 if short_options else None,
            dust="no" if short_options else None,
        )
        crispr_hits = parse_crispr_blast(
            crispr_output,
            min_identity=crispr_min_identity,
            min_coverage=crispr_min_coverage,
        )
        for _, row in crispr_hits.iterrows():
            spacer_id = str(row["spacer_id"])
            host = _mapping_lookup(db.crispr_acc_to_host, spacer_id)
            if host is None:
                continue
            host_name = str(host)
            fallback = _mapping_lookup(genus_to_host_lineage, host_name, "")
            evidence_by_method["crispr_db"][str(row["contig_id"])] = Evidence(
                host=host_name,
                score=float(row["identity"]) / 100.0,
                ncbi_lineage=_lineage_string(
                    _mapping_lookup(host_acc_to_ncbi, spacer_id, fallback)
                ),
                gtdb_lineage=_lineage_string(
                    _mapping_lookup(host_acc_to_gtdb, spacer_id, "")
                ),
            )
        logger.info(
            "Database CRISPR assigned %d vOTUs after identity and coverage filters",
            len(evidence_by_method["crispr_db"]),
        )
    else:
        logger.info("Database CRISPR evidence was disabled")

    logger.info("[7/8] Evaluating optional MAG evidence")
    if have_mags:
        work_root = Path(out_dir)

        if mag_crispr_enabled:
            logger.info("Running CRT and MAG CRISPR spacer matching")
            crt_dir = work_root / "mag_crispr" / "crt"
            crt_dir.mkdir(parents=True, exist_ok=True)
            spacer_records = []
            successful_crt_runs = 0
            crt_jar = str(Path(db_dir) / "CRT1.2-CLI.jar")
            for mag_id, mag_fasta in sorted(mag_fastas.items()):
                crt_output = crt_dir / f"{mag_id}.crispr"
                try:
                    run_crt(crt_jar, mag_fasta, str(crt_output))
                    successful_crt_runs += 1
                except RuntimeError as error:
                    logger.warning("CRT failed for MAG %s: %s", mag_id, error)
                    continue
                for spacer_id, sequence in parse_crt_spacers(str(crt_output), mag_id):
                    spacer_records.append(
                        SeqRecord(Seq(sequence), id=spacer_id, description="")
                    )
            if not successful_crt_runs:
                raise RuntimeError("CRT failed for every supplied MAG")

            spacer_fasta = work_root / "CRISPRs_MAGs.fa"
            SeqIO.write(spacer_records, spacer_fasta, "fasta")
            mag_crispr_output = work_root / "crispr_mag.tsv"
            if spacer_records:
                spacer_db = make_blastdb(
                    str(spacer_fasta), dbtype="nucl", parse_seqids=True
                )
                short_options = mag_crispr_task == "blastn-short"
                run_blastn(
                    query=filtered_fa,
                    db=spacer_db,
                    out=str(mag_crispr_output),
                    task=mag_crispr_task,
                    evalue=1,
                    max_target_seqs=25,
                    threads=threads,
                    min_identity=mag_crispr_min_identity,
                    output_fields=(
                        "qseqid", "sseqid", "evalue", "pident", "length", "slen",
                    ),
                    gap_open=10 if short_options else None,
                    penalty=-1 if short_options else None,
                    gap_extend=2 if short_options else None,
                    word_size=7 if short_options else None,
                    dust="no" if short_options else None,
                )
                mag_crispr_hits = parse_mag_crispr_hits(
                    str(mag_crispr_output),
                    min_identity=mag_crispr_min_identity,
                    min_coverage=mag_crispr_min_coverage,
                )
            else:
                mag_crispr_output.write_text("", encoding="utf-8")
                mag_crispr_hits = parse_mag_crispr_hits(str(mag_crispr_output))
                logger.info("CRT found no valid spacers; MAG CRISPR evidence was skipped")
            mag_crispr_hits.to_csv(
                work_root / "CRISPRs_alignment_MAG.tsv", sep="\t", index=False
            )
            for _, row in mag_crispr_hits.iterrows():
                evidence_by_method["crispr_mag"][str(row["contig_id"])] = _mag_evidence(
                    str(row["mag_id"]),
                    float(row["identity"]) / 100.0,
                    gtdb_taxonomy,
                )
            logger.info(
                "MAG CRISPR assigned %d vOTUs from %d valid spacers",
                len(evidence_by_method["crispr_mag"]),
                len(spacer_records),
            )
        else:
            logger.info("MAG CRISPR evidence was disabled")

        prophage_output = os.path.join(out_dir, "prophage_blastn.tsv")
        run_per_mag_prophage_search(
            filtered_fa,
            mag_fastas,
            str(work_root / "prophage"),
            prophage_output,
            threads=threads,
            identity_cutoff=prophage_min_identity,
        )
        prophage_hits = parse_blastn_prophage(
            prophage_output,
            min_identity=prophage_min_identity,
            min_coverage=prophage_min_coverage,
            min_length=prophage_min_length,
        )
        prophage_predictions = build_prophage_predictions(prophage_hits, gtdb_taxonomy)
        for contig_id, values in prophage_predictions.items():
            best_hit = prophage_hits[
                prophage_hits["contig_id"] == contig_id
            ].sort_values(
                ["align_len", "identity", "bitscore"],
                ascending=[False, False, False],
            ).iloc[0]
            _, score, _ = values
            evidence_by_method["prophage"][contig_id] = _mag_evidence(
                str(best_hit["mag_id"]), float(score), gtdb_taxonomy
            )

        if mag_trna_enabled:
            logger.info("Running ARAGORN and MAG tRNA matching")
            trna_dir = work_root / "mag_trna" / "aragorn"
            trna_dir.mkdir(parents=True, exist_ok=True)
            trna_records = []
            successful_aragorn_runs = 0
            for mag_id, mag_fasta in sorted(mag_fastas.items()):
                output_fasta = trna_dir / f"{mag_id}.fa"
                try:
                    run_aragorn(mag_fasta, str(output_fasta))
                    successful_aragorn_runs += 1
                except RuntimeError as error:
                    logger.warning("ARAGORN failed for MAG %s: %s", mag_id, error)
                    continue
                for index, record in enumerate(SeqIO.parse(output_fasta, "fasta")):
                    record.id = f"{mag_id}_{index}"
                    record.description = ""
                    trna_records.append(record)
            if not successful_aragorn_runs:
                raise RuntimeError("ARAGORN failed for every supplied MAG")

            trna_fasta = work_root / "tRNA_MAGs.fa"
            SeqIO.write(trna_records, trna_fasta, "fasta")
            trna_blast_output = work_root / "blastn_tRNA.tsv"
            if trna_records:
                trna_db = make_blastdb(
                    str(trna_fasta), dbtype="nucl", parse_seqids=True
                )
                run_blastn(
                    query=filtered_fa,
                    db=trna_db,
                    out=str(trna_blast_output),
                    task="blastn",
                    evalue=1,
                    max_target_seqs=25,
                    threads=threads,
                    min_identity=mag_trna_min_identity,
                    output_fields=(
                        "qseqid", "sseqid", "evalue", "pident", "length", "slen",
                    ),
                )
                trna_hits = parse_mag_trna_hits(
                    str(trna_blast_output),
                    min_identity=mag_trna_min_identity,
                    min_coverage=mag_trna_min_coverage,
                )
            else:
                trna_blast_output.write_text("", encoding="utf-8")
                trna_hits = parse_mag_trna_hits(str(trna_blast_output))
                logger.info("ARAGORN found no tRNAs; MAG tRNA evidence was skipped")
            trna_hits.to_csv(work_root / "tRNA_MAGs.tsv", sep="\t", index=False)
            for _, row in trna_hits.iterrows():
                evidence_by_method["trna_mag"][str(row["contig_id"])] = _mag_evidence(
                    str(row["mag_id"]),
                    float(row["identity"]) / 100.0,
                    gtdb_taxonomy,
                )
            logger.info("MAG tRNA assigned %d vOTUs", len(evidence_by_method["trna_mag"]))
        else:
            logger.info("MAG tRNA evidence was disabled")

        if mag_kmer_enabled:
            logger.info("Running CHERRY five-model 4-mer ranking and protein validation")
            virus_table, mag_table, virus_lengths = build_cherry_kmer_tables(
                filtered_fa, mag_fastas
            )
            kmer_rankings = predict_cherry_kmer_hosts(
                virus_table,
                mag_table,
                virus_lengths,
                db.kmer_models_dir,
            )
            kmer_rankings.to_csv(
                work_root / "kmer_model_rankings.tsv", sep="\t", index=False
            )

            mag_protein_dir = work_root / "mag_kmer" / "proteins"
            mag_alignment_dir = work_root / "mag_kmer" / "alignments"
            mag_protein_dir.mkdir(parents=True, exist_ok=True)
            mag_alignment_dir.mkdir(parents=True, exist_ok=True)
            protein_hit_tables = []
            for mag_id, mag_fasta in sorted(mag_fastas.items()):
                mag_protein_fasta = mag_protein_dir / f"{mag_id}.faa"
                run_prodigal_gv(mag_fasta, str(mag_protein_fasta))
                if not mag_protein_fasta.is_file() or mag_protein_fasta.stat().st_size == 0:
                    logger.warning(
                        "Prodigal-gv predicted no proteins for MAG %s; it cannot validate k-mer links",
                        mag_id,
                    )
                    continue
                mag_protein_db = make_diamond_db(str(mag_protein_fasta))
                alignment_file = mag_alignment_dir / f"{mag_id}.tsv"
                run_diamond_blastp(
                    protein_fa,
                    mag_protein_db,
                    str(alignment_file),
                    threads=threads,
                    sensitive=None,
                    evalue=None,
                    max_target_seqs=None,
                    query_cover=mag_kmer_protein_coverage,
                    subject_cover=mag_kmer_protein_coverage,
                )
                alignment = _read_diamond(str(alignment_file))
                if alignment.empty:
                    continue
                alignment["contig_id"] = alignment["qseqid"].str.rsplit(
                    "_", n=1
                ).str[0]
                alignment["mag_id"] = str(mag_id)
                protein_hit_tables.append(
                    alignment.loc[:, ["contig_id", "mag_id", "pident"]]
                )
            if protein_hit_tables:
                mag_protein_hits = pd.concat(protein_hit_tables, ignore_index=True)
                mag_protein_hits = mag_protein_hits.groupby(
                    ["contig_id", "mag_id"], as_index=False
                )["pident"].max()
            else:
                mag_protein_hits = pd.DataFrame(
                    columns=["contig_id", "mag_id", "pident"]
                )
            mag_protein_hits.to_csv(
                work_root / "MAG_protein_alignment.tsv", sep="\t", index=False
            )
            verified_kmer = reorganize_cherry_kmer_predictions(
                kmer_rankings, mag_protein_hits, gtdb_taxonomy
            )
            verified_kmer.to_csv(
                work_root / "kmer_predictions_verified.tsv", sep="\t", index=False
            )
            for _, row in verified_kmer.iterrows():
                evidence_by_method["kmer_mag"][str(row["contig_id"])] = Evidence(
                    host=str(row["host"]),
                    score=float(row["score"]),
                    gtdb_lineage=str(row["gtdb_lineage"]),
                    mag_id=str(row["mag_id"]),
                )
            logger.info(
                "CHERRY k-mer ranking produced %d candidates; protein evidence validated %d",
                len(kmer_rankings),
                len(verified_kmer),
            )
        else:
            logger.info("MAG k-mer evidence was disabled")

        logger.info(
            "MAG evidence totals: CRISPR=%d; prophage=%d; tRNA=%d; k-mer=%d",
            len(evidence_by_method["crispr_mag"]),
            len(evidence_by_method["prophage"]),
            len(evidence_by_method["trna_mag"]),
            len(evidence_by_method["kmer_mag"]),
        )
    else:
        logger.info("MAG evidence is not enabled in basic mode")

    logger.info("[8/8] Merging evidence and writing canonical results")
    results_map = {
        genome_id: HostPredictionResult(genome_id, genome.length)
        for genome_id, genome in genomes.items()
    }
    ordered_methods = sorted(METHOD_PRIORITY, key=METHOD_PRIORITY.get)
    for genome_id, result in results_map.items():
        candidates = []
        for method in ordered_methods:
            if method == "unclassified":
                continue
            evidence = evidence_by_method[method].get(genome_id)
            if evidence:
                candidates.append((method, evidence))
        if candidates:
            primary_method, primary_evidence = candidates[0]
            _apply_evidence(result, primary_method, primary_evidence)
        alternatives = []
        seen_hosts = {result.host}
        for method, evidence in candidates[1:]:
            if evidence.host in seen_hosts:
                continue
            seen_hosts.add(evidence.host)
            alternatives.append(f"{evidence.host}({method}:{evidence.score:.2f})")
        result.alt_hosts = ";".join(alternatives[:max_alt_hosts])

    rows = [
        {
            "accession": result.accession,
            "length": result.length,
            "host": result.host,
            "host_ncbi_lineage": result.host_ncbi_lineage,
            "host_gtdb_lineage": result.host_gtdb_lineage,
            "score": round(result.score, 4),
            "method": result.method,
            "mag_id": result.mag_id,
            "alt_hosts": result.alt_hosts,
        }
        for result in results_map.values()
    ]
    dataframe = pd.DataFrame(rows)
    output_path = os.path.join(out_dir, "host_prediction.tsv")
    dataframe.to_csv(output_path, sep="\t", index=False)

    classified = int((dataframe["host"] != "unclassified").sum())
    logger.info("Prediction complete: %d/%d vOTUs classified", classified, len(dataframe))
    for method, count in dataframe["method"].value_counts().to_dict().items():
        logger.info("Evidence method %s: %d vOTUs", method, count)
    logger.info("Results written to %s", output_path)
    return dataframe
