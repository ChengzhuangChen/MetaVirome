"""Map virus predictions to source contigs and build supported sets."""

import csv
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import shutil
from collections import defaultdict
from typing import DefaultDict, Dict, Iterable, Iterator, List, Mapping, Optional, Set, Tuple


METHOD_ORDER = ("VIBRANT", "VirSorter2", "geNomad")


@dataclass(frozen=True)
class ConsensusResult:
    final_fasta: Path
    consensus_fasta: Path
    consensus_ids: Path
    support_matrix: Path
    relationship_summary: Path
    unmatched_headers: Path
    consensus_count: int
    unmatched_count: int
    method_prediction_counts: Dict[str, int]
    method_matched_counts: Dict[str, int]


def read_fasta(path: Path) -> Iterator[Tuple[str, str]]:
    header = None
    chunks: List[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith(">"):
                if header is not None:
                    yield header, "".join(chunks).upper()
                header = line[1:]
                chunks = []
            else:
                if header is None:
                    raise ValueError(f"{path}: FASTA sequence appears before header")
                chunks.append(line)
    if header is not None:
        yield header, "".join(chunks).upper()


def first_token(header: str) -> str:
    return header.split()[0]


def sequence_digest(sequence: str) -> str:
    return hashlib.sha256(sequence.encode("ascii")).hexdigest()


def id_candidates(header: str) -> List[str]:
    """Generate source-ID candidates from tool-specific FASTA headers."""
    token = first_token(header)
    candidates = [token]
    if "||" in token:
        candidates.append(token.split("||", 1)[0])
    candidates.extend(
        [
            re.sub(r"\|provirus_[^|]+$", "", token, flags=re.IGNORECASE),
            re.sub(r"_provirus_[0-9]+$", "", token, flags=re.IGNORECASE),
            re.sub(r"_fragment_[0-9]+$", "", token, flags=re.IGNORECASE),
            re.sub(r"\|[0-9]+[-_][0-9]+$", "", token),
        ]
    )
    result = []
    seen = set()
    for candidate in candidates:
        if candidate and candidate not in seen:
            seen.add(candidate)
            result.append(candidate)
    return result


def _write_fasta(records: Iterable[Tuple[str, str]], path: Path) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for header, sequence in records:
            handle.write(f">{header}\n")
            for start in range(0, len(sequence), 80):
                handle.write(sequence[start : start + 80] + "\n")


def build_consensus(
    input_fasta: Path,
    method_fastas: Mapping[str, Path],
    output_dir: Path,
    minimum_support: int,
    result_prefix: str = "consensus_2of3",
    summary_label: Optional[str] = None,
) -> ConsensusResult:
    """Build source contigs supported by at least ``minimum_support`` tools."""
    if not input_fasta.is_file():
        raise FileNotFoundError(f"Input FASTA does not exist: {input_fasta}")
    if not method_fastas:
        raise ValueError("At least one virus identification method is required.")
    unknown_methods = set(method_fastas) - set(METHOD_ORDER)
    if unknown_methods:
        raise ValueError(f"Unknown methods: {sorted(unknown_methods)}")
    if not 1 <= minimum_support <= len(method_fastas):
        raise ValueError(
            "minimum_support must be between 1 and the number of methods"
        )
    if not result_prefix or Path(result_prefix).name != result_prefix:
        raise ValueError("result_prefix must be a plain file name prefix")

    methods = [name for name in METHOD_ORDER if name in method_fastas]
    original_records: List[Tuple[str, str, str]] = []
    original_by_id: Dict[str, Tuple[str, str]] = {}
    hash_to_ids: DefaultDict[str, List[str]] = defaultdict(list)
    for header, sequence in read_fasta(input_fasta):
        contig_id = first_token(header)
        if contig_id in original_by_id:
            raise ValueError(f"Duplicate input FASTA ID: {contig_id}")
        original_records.append((contig_id, header, sequence))
        original_by_id[contig_id] = (header, sequence)
        hash_to_ids[sequence_digest(sequence)].append(contig_id)
    if not original_records:
        raise ValueError(f"Input FASTA has no sequences: {input_fasta}")

    calls: Dict[str, Set[str]] = {name: set() for name in methods}
    method_prediction_counts: Dict[str, int] = {}
    method_matched_counts: Dict[str, int] = {}
    unmatched: List[Tuple[str, str, int]] = []
    for method in methods:
        prediction_fasta = method_fastas[method]
        if not prediction_fasta.is_file():
            raise FileNotFoundError(
                f"{method} prediction FASTA does not exist: {prediction_fasta}"
            )
        prediction_count = 0
        matched_count = 0
        for header, sequence in read_fasta(prediction_fasta):
            prediction_count += 1
            matched_id = next(
                (
                    candidate
                    for candidate in id_candidates(header)
                    if candidate in original_by_id
                ),
                None,
            )
            if matched_id is None:
                digest_matches = hash_to_ids.get(sequence_digest(sequence), [])
                if len(digest_matches) == 1:
                    matched_id = digest_matches[0]
            if matched_id is None:
                unmatched.append((method, first_token(header), len(sequence)))
            else:
                calls[method].add(matched_id)
                matched_count += 1
        if prediction_count > 0 and matched_count == 0:
            raise ValueError(
                f"None of the {method} prediction records could be mapped back "
                "to the filtered input contigs; inspect FASTA header conventions."
            )
        method_prediction_counts[method] = prediction_count
        method_matched_counts[method] = matched_count

    output_dir.mkdir(parents=True, exist_ok=True)
    support_matrix = output_dir / "virus_method_support.tsv"
    consensus_ids_file = output_dir / f"{result_prefix}.ids.txt"
    consensus_fasta = output_dir / f"{result_prefix}.fasta"
    final_fasta = output_dir / "final_virus_contigs.fasta"
    relationship_summary = output_dir / "set_relationship_summary.tsv"
    unmatched_headers = output_dir / "unmatched_prediction_headers.tsv"

    rows = []
    combination_counts: DefaultDict[str, int] = defaultdict(int)
    consensus_ids: List[str] = []
    for contig_id, _header, _sequence in original_records:
        flags = [int(contig_id in calls[method]) for method in methods]
        support_count = sum(flags)
        if support_count == 0:
            continue
        detected_by = "+".join(
            method for method, flag in zip(methods, flags) if flag
        )
        combination_counts[detected_by] += 1
        rows.append((contig_id, *flags, support_count, detected_by))
        if support_count >= minimum_support:
            consensus_ids.append(contig_id)

    with support_matrix.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(
            ["contig_id", *methods, "support_count", "detected_by"]
        )
        writer.writerows(rows)

    consensus_ids_file.write_text(
        "".join(f"{contig_id}\n" for contig_id in consensus_ids),
        encoding="utf-8",
    )
    consensus_id_set = set(consensus_ids)
    _write_fasta(
        (
            (header, sequence)
            for contig_id, header, sequence in original_records
            if contig_id in consensus_id_set
        ),
        consensus_fasta,
    )
    shutil.copyfile(consensus_fasta, final_fasta)

    with relationship_summary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["combination", "contig_count"])
        combinations = []
        for mask in range(1, 1 << len(methods)):
            combinations.append(
                "+".join(
                    method
                    for index, method in enumerate(methods)
                    if mask & (1 << index)
                )
            )
        for combination in combinations:
            writer.writerow([combination, combination_counts[combination]])
        final_summary_label = summary_label or (
            f"consensus_at_least_{minimum_support}_of_{len(methods)}"
        )
        writer.writerow([final_summary_label, len(consensus_ids)])

    with unmatched_headers.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["method", "prediction_header", "sequence_length"])
        writer.writerows(unmatched)

    return ConsensusResult(
        final_fasta=final_fasta,
        consensus_fasta=consensus_fasta,
        consensus_ids=consensus_ids_file,
        support_matrix=support_matrix,
        relationship_summary=relationship_summary,
        unmatched_headers=unmatched_headers,
        consensus_count=len(consensus_ids),
        unmatched_count=len(unmatched),
        method_prediction_counts=method_prediction_counts,
        method_matched_counts=method_matched_counts,
    )
