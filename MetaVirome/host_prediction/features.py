"""Core feature calculations for the MetaVirome host-prediction engine."""

import pandas as pd
import numpy as np
from collections import Counter
from itertools import product
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Sequence


AAI_COLUMNS = (
    "query", "target", "aai", "sgenes", "qcov", "tcov", "qgenes", "tgenes",
)


# ============================================================
#  K-mer frequencies
# ============================================================

def count_kmer(seq: str, k: int = 4) -> Counter:
    """Count k-mers in one sequence while ignoring k-mers that contain N."""
    counts = Counter()
    for i in range(len(seq) - k + 1):
        kmer = seq[i : i + k]
        if "N" not in kmer:
            counts[kmer] += 1
    return counts


def count_virus_kmers(fasta_file: str, k: int = 4) -> Dict[str, Counter]:
    """Count k-mers for every vOTU sequence in a FASTA file."""
    from Bio import SeqIO
    result = {}
    for record in SeqIO.parse(fasta_file, "fasta"):
        result[record.id] = count_kmer(str(record.seq), k)
    return result


def kmer_to_dataframe(kmer_dict: Dict[str, Counter]) -> pd.DataFrame:
    """Convert k-mer counts to a normalized sequence-by-k-mer table."""
    all_kmers = set()
    for cnt in kmer_dict.values():
        all_kmers.update(cnt.keys())
    rows = {}
    for seq_id, cnt in kmer_dict.items():
        total = sum(cnt.values())
        rows[seq_id] = {km: cnt.get(km, 0) / total for km in all_kmers}
    return pd.DataFrame.from_dict(rows, orient="index")


CHERRY_FOUR_MERS = tuple(
    sorted("".join(item) for item in product("ACGT", repeat=4))
)


def cherry_four_mer_frequencies(sequence: str) -> np.ndarray:
    """Return the fixed 256-feature vector used by the CHERRY models.

    CHERRY divides each valid four-mer count by ``sequence_length - 1``.
    This denominator is retained for model compatibility.
    """
    sequence = str(sequence).upper()
    denominator = len(sequence) - 1
    if denominator <= 0:
        return np.zeros(len(CHERRY_FOUR_MERS), dtype=np.float32)
    counts = Counter(
        sequence[index:index + 4]
        for index in range(max(0, len(sequence) - 3))
        if set(sequence[index:index + 4]) <= {"A", "C", "G", "T"}
    )
    return np.asarray(
        [counts[kmer] / denominator for kmer in CHERRY_FOUR_MERS],
        dtype=np.float32,
    )


def build_cherry_kmer_tables(
    virus_fasta: str,
    mag_fastas: Dict[str, str],
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, int]]:
    """Build CHERRY-compatible viral and concatenated-MAG four-mer tables."""
    from Bio import SeqIO

    virus_rows = {}
    virus_lengths = {}
    for record in SeqIO.parse(virus_fasta, "fasta"):
        sequence = str(record.seq)
        virus_rows[str(record.id)] = cherry_four_mer_frequencies(sequence)
        virus_lengths[str(record.id)] = len(sequence)

    mag_rows = {}
    for mag_id, fasta_path in sorted(mag_fastas.items()):
        sequence = "".join(str(record.seq) for record in SeqIO.parse(fasta_path, "fasta"))
        mag_rows[str(mag_id)] = cherry_four_mer_frequencies(sequence)

    columns = list(CHERRY_FOUR_MERS)
    return (
        pd.DataFrame.from_dict(virus_rows, orient="index", columns=columns),
        pd.DataFrame.from_dict(mag_rows, orient="index", columns=columns),
        virus_lengths,
    )


def cherry_model_bucket(sequence_length: int) -> Optional[int]:
    """Select the CHERRY length-specific isolation-forest model number."""
    if sequence_length > 12500:
        return 1
    if sequence_length > 7500:
        return 2
    if sequence_length > 4000:
        return 3
    if sequence_length > 2000:
        return 4
    if sequence_length > 4:
        return 5
    return None


def predict_cherry_kmer_hosts(
    virus_table: pd.DataFrame,
    mag_table: pd.DataFrame,
    virus_lengths: Dict[str, int],
    model_dir: str,
) -> pd.DataFrame:
    """Rank MAGs with the five length-specific CHERRY isolation forests."""
    output_columns = [
        "contig_id", "mag_id", "model_bucket", "raw_model_score",
    ]
    if virus_table.empty or mag_table.empty:
        return pd.DataFrame(columns=output_columns)

    try:
        import joblib
    except ImportError as error:
        raise RuntimeError(
            "MAG k-mer prediction requires joblib in the Virome-cherry environment"
        ) from error

    models = {}
    model_root = Path(model_dir)
    rows = []
    for contig_id, virus_features in virus_table.iterrows():
        bucket = cherry_model_bucket(int(virus_lengths.get(str(contig_id), 0)))
        if bucket is None:
            continue
        if bucket not in models:
            model_path = model_root / f"{bucket}.m"
            try:
                models[bucket] = joblib.load(model_path)
            except Exception as error:
                raise RuntimeError(
                    f"Unable to load CHERRY k-mer model: {model_path}"
                ) from error

        # The upstream arithmetic simplifies to virus minus each MAG vector.
        differences = virus_features.to_numpy(dtype=np.float32) - mag_table.to_numpy(
            dtype=np.float32
        )
        scores = models[bucket].score_samples(differences)
        best_index = int(np.argmax(scores))
        rows.append(
            {
                "contig_id": str(contig_id),
                "mag_id": str(mag_table.index[best_index]),
                "model_bucket": bucket,
                "raw_model_score": float(scores[best_index]),
            }
        )
    return pd.DataFrame(rows, columns=output_columns)


# ============================================================
#  Average amino-acid identity
# ============================================================

def compute_aai(diamond_out: str, genome_sizes: Dict[str, int],
                is_db_results: bool = False) -> pd.DataFrame:
    """Calculate pairwise genome AAI values from DIAMOND output.

    Args:
        diamond_out: DIAMOND BLASTP output in 12-column format.
        genome_sizes: Protein count for each genome or vOTU.
        is_db_results: Duplicate reversed pairs when database symmetry is needed.

    Returns:
        A table with query, target, AAI, shared genes, and coverage values.
    """
    columns = [
        "qseqid", "sseqid", "pident", "length", "mismatch", "gapopen",
        "qstart", "qend", "sstart", "send", "evalue", "bitscore",
    ]
    try:
        df = pd.read_csv(diamond_out, sep="\t", names=columns)
    except pd.errors.EmptyDataError:
        df = pd.DataFrame(columns=columns)
    if df.empty:
        return pd.DataFrame(columns=AAI_COLUMNS)

    # Protein IDs are expected to end in an underscore followed by an ORF number.
    df["query"] = df["qseqid"].str.rsplit("_", n=1).str[0]
    df["target"] = df["sseqid"].str.rsplit("_", n=1).str[0]

    # Add reversed pairs when a symmetric comparison table is required.
    if is_db_results:
        swapped = df.copy()
        swapped["query"], swapped["target"] = df["target"], df["query"]
        df = pd.concat([df, swapped], ignore_index=True)

    # Keep the best protein hit for each query protein and target genome.
    df = df.sort_values("bitscore", ascending=False)
    df = df.drop_duplicates(["query", "target", "qseqid"], keep="first")

    # Mean identity is AAI; the hit count is the number of shared genes.
    grouped = (
        df.groupby(["query", "target"])
        .agg(aai=("pident", "mean"), sgenes=("qseqid", "count"))
        .reset_index()
    )

    grouped["qgenes"] = grouped["query"].map(genome_sizes)
    grouped["tgenes"] = grouped["target"].map(genome_sizes)
    grouped = grouped.dropna(subset=["qgenes", "tgenes"])
    grouped = grouped[(grouped["qgenes"] > 0) & (grouped["tgenes"] > 0)]
    grouped["qcov"] = 100.0 * grouped["sgenes"] / grouped["qgenes"]
    grouped["tcov"] = 100.0 * grouped["sgenes"] / grouped["tgenes"]
    grouped[["qcov", "tcov"]] = grouped[["qcov", "tcov"]].replace(
        [np.inf, -np.inf], np.nan
    )

    return grouped


def combine_aai_tables(*tables: pd.DataFrame) -> pd.DataFrame:
    """Combine calculated and precomputed AAI tables using one schema."""
    normalized = []
    for table in tables:
        if table is None or table.empty:
            continue
        missing = set(AAI_COLUMNS) - set(table.columns)
        if missing:
            raise ValueError(
                "AAI table is missing required columns: " + ", ".join(sorted(missing))
            )
        normalized.append(table.loc[:, AAI_COLUMNS].copy())
    if not normalized:
        return pd.DataFrame(columns=AAI_COLUMNS)
    combined = pd.concat(normalized, ignore_index=True)
    combined = combined.dropna(subset=["query", "target", "aai", "sgenes"])
    combined = combined[combined["query"] != combined["target"]]
    return combined.drop_duplicates(
        ["query", "target"], keep="first"
    ).reset_index(drop=True)


# ============================================================
#  Taxonomic LCA calculations
# ============================================================

def find_lineage(taxid: int, taxid2parent: Dict[int, int]) -> List[int]:
    """Trace a taxid through its ancestors to the NCBI taxonomy root."""
    lineage = []
    current = taxid
    while current != 1 and current in taxid2parent:
        lineage.append(current)
        current = taxid2parent[current]
    lineage.append(1)
    return lineage


def find_lca_for_orf(hits: List[Tuple[str, float]],
                     fastaid2lca: Dict[str, int],
                     taxid2parent: Dict[int, int]) -> Tuple:
    """Find the lowest common ancestor of the reference hits for one ORF."""
    lineages = []
    top_score = 0.0
    for hit_id, score in hits:
        if score > top_score:
            top_score = score
        taxid = fastaid2lca.get(hit_id)
        if taxid is None:
            taxid = fastaid2lca.get(str(hit_id).rsplit("_", 1)[0])
        if taxid:
            lineages.append(find_lineage(taxid, taxid2parent))

    if not lineages:
        return ("no taxid found", top_score)

    overlap = set.intersection(*map(set, lineages))
    for taxid in lineages[0]:
        if taxid in overlap:
            return (taxid, top_score)
    return ("no common ancestor", top_score)


def find_weighted_lca(orf_hits: List[Tuple[int, float]],
                      taxid2parent: Dict[int, int],
                      threshold: float = 0.5) -> Tuple:
    """Calculate a weighted LCA from all taxonomic ORF assignments.

    Args:
        orf_hits: Best taxid and score for each ORF.
        taxid2parent: NCBI child-to-parent mapping.
        threshold: Minimum cumulative support required for a candidate taxid.

    Returns:
        The best lineage and its normalized support values, or an error label.
    """
    lineages = []
    scores_list = []
    total_score = 0.0

    for taxid, score in orf_hits:
        if isinstance(taxid, int):
            lineage = find_lineage(taxid, taxid2parent)
            lineages.append(lineage)
            scores_list.append(score)
            total_score += score

    if not lineages:
        return ("no ORFs with taxids", None)

    # Accumulate support for every ancestor represented by each ORF.
    taxid_cumulative = {}
    for lineage, score in zip(lineages, scores_list):
        for t in lineage:
            taxid_cumulative[t] = taxid_cumulative.get(t, 0) + score

    # Retain lineages whose cumulative support passes the threshold.
    valid = []
    for taxid, cum_score in taxid_cumulative.items():
        ratio = cum_score / total_score
        if ratio >= threshold:
            lineage = find_lineage(taxid, taxid2parent)
            scores = [taxid_cumulative.get(t, 0) / total_score for t in lineage]
            valid.append((lineage, scores))

    if not valid:
        return ("no lineage above threshold", None)

    valid.sort(key=lambda x: (len(x[0]), sum(x[1])), reverse=True)
    return valid[0]


def convert_lineage_to_names(lineage: List[int], scores: List[float],
                              taxid2name: Dict[int, str],
                              taxid2rank: Dict[int, str]) -> Tuple[str, str]:
    """Convert a taxid lineage to readable rank-prefixed names."""
    named = []
    str_scores = []
    for taxid, score in zip(lineage, scores):
        if taxid == 1:
            continue
        name = taxid2name.get(taxid, "unknown")
        rank = taxid2rank.get(taxid, "unknown")
        if rank in ("no rank",):
            continue
        named.append(f"{rank}:{name}")
        str_scores.append(f"{score:.2f}")
    return ";".join(named[::-1]), ";".join(str_scores[::-1])


def lineage_rank_name(lineage: List[int], scores: List[float],
                      taxid2rank: Dict[int, str], taxid2name: Dict[int, str],
                      rank: str) -> Tuple[Optional[str], float]:
    """Return a taxonomy name and support for a requested lineage rank."""
    for index, taxid in enumerate(lineage):
        if taxid2rank.get(taxid) == rank:
            support = scores[index] if scores and index < len(scores) else 0.0
            name = taxid2name.get(taxid)
            return (str(name), float(support)) if name else (None, float(support))
    return None, 0.0


# ============================================================
#  Protein network construction and clustering
# ============================================================

def build_network_from_aai(aai_df: pd.DataFrame,
                           aai_threshold: float = 75.0,
                           cov_threshold: float = 80.0,
                           share_threshold: int = 15) -> pd.DataFrame:
    """Build a weighted ABC network for MCL from filtered AAI values.

    Filtering rules:
      - aai >= aai_threshold
      - qcov >= cov_threshold OR tcov >= cov_threshold OR sgenes >= share_threshold
    """
    def passes(row):
        if row["aai"] < aai_threshold:
            return False
        if (row["qcov"] >= cov_threshold or
            row["tcov"] >= cov_threshold or
            row["sgenes"] >= share_threshold):
            return True
        return False

    filtered = aai_df[aai_df.apply(passes, axis=1)].copy()

    # Weight combines amino-acid identity with the larger genome coverage.
    filtered["weight"] = (
        filtered["aai"] / 100 * filtered[["qcov", "tcov"]].max(axis=1) / 100
    )

    return filtered[["query", "target", "weight"]]


def reference_cluster_predictions(
    contig_to_cluster: Dict[str, str],
    query_ids: List[str],
    classified_query_hosts: Dict[str, Tuple[str, float, str, str]],
    member_lengths: Optional[Dict[str, int]] = None,
    reference_ids: Optional[Sequence[str]] = None,
) -> Dict[str, Tuple[str, float, str, str]]:
    """Apply PhaBOX cluster propagation to reference-free query clusters.

    PhaBOX keeps direct weighted-LCA assignments unchanged in clusters that
    contain a reference virus. For a cluster containing only query viruses,
    the longest query with a valid assignment supplies the prediction to the
    other members of that cluster.
    """
    lengths = member_lengths or {}
    query_set = set(query_ids)
    reference_clusters = {
        cluster_id
        for reference_id in (reference_ids or ())
        if (cluster_id := contig_to_cluster.get(reference_id)) is not None
    }
    cluster_candidates: Dict[
        str, List[Tuple[str, Tuple[str, float, str, str]]]
    ] = {}
    for query_id, evidence in classified_query_hosts.items():
        if query_id not in query_set:
            continue
        cluster_id = contig_to_cluster.get(query_id)
        if cluster_id:
            cluster_candidates.setdefault(cluster_id, []).append(
                (query_id, evidence)
            )

    predictions = {}
    for query_id in query_ids:
        cluster_id = contig_to_cluster.get(query_id)
        if cluster_id is None or cluster_id in reference_clusters:
            continue
        candidates = cluster_candidates.get(cluster_id, [])
        if not candidates:
            continue
        _, evidence = max(
            candidates,
            key=lambda item: (lengths.get(item[0], 0), item[1][1], item[0]),
        )
        predictions[query_id] = evidence
    return predictions


def load_clusters(mcl_output: str) -> Dict[str, str]:
    """Parse an MCL output file into a sequence-to-cluster mapping."""
    clusters = {}
    with open(mcl_output) as f:
        for i, line in enumerate(f):
            for contig in line.strip().split():
                clusters[contig] = f"cluster_{i}"
    return clusters


# ============================================================
#  MAG-enhanced prophage evidence
# ============================================================

def parse_blastn_prophage(blastn_out: str,
                          min_identity: float = 90.0,
                          min_coverage: float = 40.0,
                          min_length: int = 1000) -> pd.DataFrame:
    """Extract filtered vOTU-to-MAG matches from prophage BLASTN output.

    Args:
        blastn_out: BLASTN output containing qlen as column 13.
        min_identity: Minimum nucleotide identity percentage.
        min_coverage: Minimum percentage of the vOTU covered by the hit.
        min_length: Minimum aligned length in bp.

    Returns:
        A table of vOTU IDs, MAG IDs, identity, length, coverage, and bitscore.
    """
    cols = ["qseqid", "sseqid", "pident", "length",
            "mismatch", "gapopen", "qstart", "qend",
            "sstart", "send", "evalue", "bitscore", "qlen"]
    try:
        df = pd.read_csv(blastn_out, sep="\t", names=cols)
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=["contig_id", "mag_id", "identity",
                                       "align_len", "query_cov", "bitscore"])

    if df.empty:
        return pd.DataFrame(columns=["contig_id", "mag_id", "identity",
                                       "align_len", "query_cov", "bitscore"])

    df["mag_id"] = df["sseqid"].str.split("|").str[0]
    df["query_cov"] = 100.0 * df["length"] / df["qlen"]

    filtered = df[
        (df["pident"] >= min_identity) &
        (df["length"] >= min_length) &
        (df["query_cov"] >= min_coverage)
    ].copy()

    if filtered.empty:
        return pd.DataFrame(columns=["contig_id", "mag_id", "identity",
                                       "align_len", "query_cov", "bitscore"])

    # PhaBOX selects prophage candidates by aligned length across MAGs.
    filtered = filtered.sort_values(
        ["length", "pident", "bitscore"],
        ascending=[False, False, False],
    )
    filtered = filtered.drop_duplicates(["qseqid", "mag_id"], keep="first")

    result = filtered[
        ["qseqid", "mag_id", "pident", "length", "query_cov", "bitscore"]
    ].copy()
    result.columns = [
        "contig_id", "mag_id", "identity", "align_len", "query_cov", "bitscore"
    ]
    result["method"] = "prophage"
    return result


def build_prophage_predictions(prophage_hits: pd.DataFrame,
                               gtdb_taxonomy: Optional[pd.DataFrame] = None
                               ) -> Dict[str, Tuple[str, float, str]]:
    """Build host predictions from filtered prophage matches.

    Returns:
        {contig_id: (host_name, confidence, lineage_string)}
    """
    predictions = {}
    if prophage_hits.empty:
        return predictions

    for contig_id, group in prophage_hits.groupby("contig_id"):
        best = group.sort_values(
            ["align_len", "identity", "bitscore"],
            ascending=[False, False, False],
        ).iloc[0]
        mag_id = best["mag_id"]
        identity = best["identity"]

        host_name = mag_id
        lineage = ""

        if gtdb_taxonomy is not None:
            mag_row = gtdb_taxonomy[gtdb_taxonomy["genome_id"] == mag_id]
            if not mag_row.empty:
                row = mag_row.iloc[0]
                parts = []
                for r in ["domain", "phylum", "class", "order", "family", "genus", "species"]:
                    val = row.get(r, "")
                    if val and val != "":
                        parts.append(f"{r[0]}:{val}")
                lineage = ";".join(parts)
                species = str(row.get("species", "")).strip()
                host_name = species or mag_id

        confidence = identity / 100.0
        predictions[contig_id] = (host_name, confidence, lineage)

    return predictions


def parse_crispr_blast(blastn_out: str,
                       min_identity: float = 90.0,
                       min_coverage: float = 90.0) -> pd.DataFrame:
    """Filter database spacer hits by identity and spacer coverage."""
    columns = [
        "qseqid", "sseqid", "pident", "length", "mismatch", "gapopen",
        "qstart", "qend", "sstart", "send", "evalue", "bitscore", "slen",
    ]
    output_columns = [
        "contig_id", "spacer_id", "identity", "spacer_coverage", "bitscore",
    ]
    try:
        dataframe = pd.read_csv(blastn_out, sep="\t", names=columns)
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=output_columns)
    if dataframe.empty:
        return pd.DataFrame(columns=output_columns)

    dataframe = dataframe[dataframe["slen"] > 0].copy()
    dataframe["spacer_coverage"] = 100.0 * dataframe["length"] / dataframe["slen"]
    dataframe = dataframe[
        (dataframe["pident"] >= min_identity)
        & (dataframe["spacer_coverage"] >= min_coverage)
    ]
    if dataframe.empty:
        return pd.DataFrame(columns=output_columns)
    dataframe = dataframe.sort_values(
        ["bitscore", "pident", "spacer_coverage"], ascending=False
    ).drop_duplicates("qseqid", keep="first")
    result = dataframe[
        ["qseqid", "sseqid", "pident", "spacer_coverage", "bitscore"]
    ].copy()
    result.columns = output_columns
    return result.reset_index(drop=True)


def parse_crt_spacers(crt_output: str, mag_id: str) -> List[Tuple[str, str]]:
    """Parse valid spacer sequences from one CRT text report."""
    spacers = []
    path = Path(crt_output)
    if not path.is_file():
        return spacers
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            fields = line.rstrip("\n").split("\t")
            if len(fields) < 4:
                continue
            try:
                int(fields[0])
            except ValueError:
                continue
            sequence = fields[3].strip().upper()
            if not sequence or set(sequence) - {"A", "C", "G", "T", "N"}:
                continue
            spacers.append((f"{mag_id}_CRISPR_{len(spacers)}", sequence))
    return spacers


def parse_mag_crispr_hits(
    blastn_out: str,
    min_identity: float = 90.0,
    min_coverage: float = 90.0,
) -> pd.DataFrame:
    """Filter MAG spacer alignments using CHERRY identity and coverage rules."""
    columns = ["contig_id", "spacer_id", "evalue", "identity", "length", "slen"]
    output_columns = [
        "contig_id", "mag_id", "spacer_id", "identity", "spacer_coverage",
        "evalue",
    ]
    try:
        dataframe = pd.read_csv(blastn_out, sep="\t", names=columns)
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=output_columns)
    if dataframe.empty:
        return pd.DataFrame(columns=output_columns)
    dataframe = dataframe[dataframe["slen"] > 0].copy()
    dataframe["spacer_coverage"] = 100.0 * dataframe["length"] / dataframe["slen"]
    dataframe = dataframe[
        (dataframe["identity"] >= min_identity)
        & (dataframe["spacer_coverage"] >= min_coverage)
    ].copy()
    if dataframe.empty:
        return pd.DataFrame(columns=output_columns)
    dataframe["mag_id"] = dataframe["spacer_id"].str.split("_CRISPR_", n=1).str[0]
    dataframe = dataframe.sort_values(
        ["evalue", "identity", "spacer_coverage", "length"],
        ascending=[True, False, False, False],
    ).drop_duplicates("contig_id", keep="first")
    return dataframe.loc[:, output_columns].reset_index(drop=True)


def parse_mag_trna_hits(
    blastn_out: str,
    min_identity: float = 90.0,
    min_coverage: float = 95.0,
) -> pd.DataFrame:
    """Filter vOTU-to-MAG tRNA alignments using the PhaBOX rules."""
    columns = ["contig_id", "trna_id", "evalue", "identity", "length", "slen"]
    output_columns = [
        "contig_id", "mag_id", "trna_id", "identity", "trna_coverage", "evalue",
    ]
    try:
        dataframe = pd.read_csv(blastn_out, sep="\t", names=columns)
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=output_columns)
    if dataframe.empty:
        return pd.DataFrame(columns=output_columns)
    dataframe = dataframe[dataframe["slen"] > 0].copy()
    dataframe["trna_coverage"] = (
        100.0 * dataframe["length"] / dataframe["slen"]
    ).clip(upper=100.0)
    dataframe = dataframe[
        (dataframe["identity"] >= min_identity)
        & (dataframe["trna_coverage"] >= min_coverage)
    ].copy()
    if dataframe.empty:
        return pd.DataFrame(columns=output_columns)
    dataframe["mag_id"] = dataframe["trna_id"].str.rsplit("_", n=1).str[0]
    dataframe = dataframe.sort_values(
        ["identity", "trna_coverage", "evalue"],
        ascending=[False, False, True],
    ).drop_duplicates("contig_id", keep="first")
    return dataframe.loc[:, output_columns].reset_index(drop=True)


def gtdb_lineage_for_mag(gtdb_taxonomy: pd.DataFrame, mag_id: str) -> str:
    """Return one standard rank-prefixed GTDB lineage for a MAG."""
    if gtdb_taxonomy is None or gtdb_taxonomy.empty:
        return ""
    matches = gtdb_taxonomy[gtdb_taxonomy["genome_id"].astype(str) == str(mag_id)]
    if matches.empty:
        return ""
    row = matches.iloc[0]
    prefixes = {
        "domain": "d", "phylum": "p", "class": "c", "order": "o",
        "family": "f", "genus": "g", "species": "s",
    }
    return ";".join(
        f"{prefixes[rank]}__{str(row.get(rank, '')).strip()}"
        for rank in prefixes
        if str(row.get(rank, "")).strip()
    )


def reorganize_cherry_kmer_predictions(
    kmer_predictions: pd.DataFrame,
    protein_hits: pd.DataFrame,
    gtdb_taxonomy: Optional[pd.DataFrame],
) -> pd.DataFrame:
    """Validate CHERRY k-mer MAG rankings with viral-to-MAG protein evidence.

    Exact MAG support is preferred. If GTDB-Tk annotations are available, a
    same-species, same-genus, or same-family protein-supported MAG can validate
    the ranked MAG at the corresponding taxonomic level.
    """
    output_columns = [
        "contig_id", "host", "mag_id", "score", "match_level",
        "gtdb_lineage", "model_bucket", "raw_model_score",
    ]
    if kmer_predictions.empty or protein_hits.empty:
        return pd.DataFrame(columns=output_columns)

    hits = protein_hits.copy()
    hits["pident"] = pd.to_numeric(hits["pident"], errors="coerce")
    hits = hits.dropna(subset=["pident"])
    hits = hits.sort_values("pident", ascending=False).drop_duplicates(
        ["contig_id", "mag_id"], keep="first"
    )

    taxonomy = {}
    if gtdb_taxonomy is not None:
        taxonomy = {
            str(row["genome_id"]): {
                rank: str(row.get(rank, "")).strip()
                for rank in ("family", "genus", "species")
            }
            for _, row in gtdb_taxonomy.iterrows()
        }

    rows = []
    for _, prediction in kmer_predictions.iterrows():
        contig_id = str(prediction["contig_id"])
        predicted_mag = str(prediction["mag_id"])
        contig_hits = hits[hits["contig_id"].astype(str) == contig_id]
        if contig_hits.empty:
            continue
        exact = contig_hits[contig_hits["mag_id"].astype(str) == predicted_mag]
        if not exact.empty:
            score = float(exact["pident"].max()) / 100.0
            host = predicted_mag
            match_level = "exact"
            lineage = gtdb_lineage_for_mag(gtdb_taxonomy, predicted_mag)
        else:
            predicted_taxonomy = taxonomy.get(predicted_mag, {})
            host = ""
            match_level = ""
            lineage = ""
            for rank in ("species", "genus", "family"):
                expected = predicted_taxonomy.get(rank, "")
                if not expected:
                    continue
                supported = any(
                    taxonomy.get(str(mag_id), {}).get(rank, "") == expected
                    for mag_id in contig_hits["mag_id"]
                )
                if supported:
                    host = f"{rank}:{expected}"
                    match_level = rank
                    lineage = gtdb_lineage_for_mag(gtdb_taxonomy, predicted_mag)
                    break
            if not host:
                continue
            score = float(contig_hits["pident"].mean()) / 100.0
        rows.append(
            {
                "contig_id": contig_id,
                "host": host,
                "mag_id": predicted_mag,
                "score": score,
                "match_level": match_level,
                "gtdb_lineage": lineage,
                "model_bucket": int(prediction["model_bucket"]),
                "raw_model_score": float(prediction["raw_model_score"]),
            }
        )
    return pd.DataFrame(rows, columns=output_columns)
