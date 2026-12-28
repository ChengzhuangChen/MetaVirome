#!/usr/bin/env python3
"""Normalize DeePhage or PhaTYP results into canonical MetaVirome tables."""

import argparse
import csv
from collections import Counter
from pathlib import Path
import re
import sys


ID_COLUMNS = (
    "votu_id",
    "contig_id",
    "accession",
    "header",
    "seq_name",
    "sequence_id",
    "id",
    "name",
)
LIFESTYLE_COLUMNS = (
    "possible_lifestyle",
    "lifestyle",
    "phatyp",
    "type",
    "predicted_lifestyle",
    "prediction",
    "pred",
    "class",
    "label",
)
SCORE_COLUMNS = (
    "lifestyle_score",
    "phatyp_score",
    "phatypscore",
    "score",
    "probability",
    "confidence",
    "prediction_score",
)


def normalize_column(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def read_fasta_lengths(path: Path):
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"Input vOTU FASTA is missing or empty: {path}")
    records = []
    seen = set()
    identifier = None
    length = 0

    def finish_record():
        if identifier is None:
            return
        if length == 0:
            raise ValueError(f"Input vOTU FASTA contains an empty sequence: {identifier}")
        records.append((identifier, length))

    with path.open(encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, 1):
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith(">"):
                finish_record()
                header = line[1:].strip()
                identifier = header.split()[0] if header else ""
                if not identifier:
                    raise ValueError(f"Empty FASTA identifier at line {line_number}: {path}")
                if identifier in seen:
                    raise ValueError(f"Duplicate input vOTU identifier: {identifier}")
                seen.add(identifier)
                length = 0
            else:
                if identifier is None:
                    raise ValueError(
                        f"Sequence data precedes the first FASTA header at line {line_number}: {path}"
                    )
                length += len("".join(line.split()))
    finish_record()
    if not records:
        raise ValueError(f"Input vOTU FASTA contains no records: {path}")
    return records


def detect_delimiter(path: Path) -> str:
    with path.open(encoding="utf-8", errors="replace") as handle:
        sample = handle.read(8192)
    if not sample.strip():
        raise ValueError(f"Lifestyle result table is empty: {path}")
    try:
        return csv.Sniffer().sniff(sample, delimiters=",\t").delimiter
    except csv.Error:
        return "\t" if "\t" in sample.splitlines()[0] else ","


def resolve_column(fieldnames, candidates, label, required=True):
    normalized = {normalize_column(name): name for name in fieldnames}
    for candidate in candidates:
        if candidate in normalized:
            return normalized[candidate]
    if required:
        raise ValueError(
            f"Lifestyle table does not contain a recognized {label} column. "
            f"Observed columns: {', '.join(fieldnames)}"
        )
    return None


def normalize_lifestyle(value: str) -> str:
    raw_value = value.strip().lower()
    if raw_value in ("", "-", "na", "n/a"):
        return "not_predicted"
    normalized = normalize_column(value)
    if normalized in {
        "filtered_by_length",
        "not_predicted",
        "no_prediction",
        "unclassified",
        "unknown",
    }:
        return "not_predicted"
    if "uncertain" in normalized and (
        "temperate" in normalized or "lysogenic" in normalized
    ):
        return "uncertain_temperate"
    if "uncertain" in normalized and (
        "virulent" in normalized or "lytic" in normalized
    ):
        return "uncertain_virulent"
    if normalized == "0" or any(
        token in normalized for token in ("temperate", "lysogenic", "lysogen")
    ):
        return "temperate"
    if normalized == "1" or any(
        token in normalized for token in ("virulent", "lytic")
    ):
        return "virulent"
    raise ValueError(f"Unrecognized lifestyle label: {value!r}")


def load_predictions(path: Path):
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"Raw lifestyle result is missing or empty: {path}")
    delimiter = detect_delimiter(path)
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"Lifestyle result has no header: {path}")
        id_column = resolve_column(reader.fieldnames, ID_COLUMNS, "sequence ID")
        lifestyle_column = resolve_column(
            reader.fieldnames, LIFESTYLE_COLUMNS, "lifestyle"
        )
        score_column = resolve_column(
            reader.fieldnames, SCORE_COLUMNS, "score", required=False
        )
        predictions = {}
        for row_number, row in enumerate(reader, 2):
            raw_identifier = str(row.get(id_column, "")).strip()
            identifier = raw_identifier.split()[0] if raw_identifier else ""
            if not identifier:
                raise ValueError(f"Empty lifestyle sequence ID at row {row_number}: {path}")
            if identifier in predictions:
                raise ValueError(f"Duplicate lifestyle prediction ID: {identifier}")
            raw_label = str(row.get(lifestyle_column, "")).strip()
            lifestyle = normalize_lifestyle(raw_label)
            score = str(row.get(score_column, "")).strip() if score_column else "NA"
            if not score:
                score = "NA"
            if score != "NA":
                try:
                    float(score)
                except ValueError as error:
                    raise ValueError(
                        f"Invalid lifestyle score for {identifier}: {score!r}"
                    ) from error
            predictions[identifier] = (lifestyle, score, raw_label)
    if not predictions:
        raise ValueError(f"Lifestyle result contains no prediction rows: {path}")
    return predictions


def normalize_predictions(
    input_fasta: Path,
    raw_table: Path,
    output_table: Path,
    summary_table: Path,
    method: str,
    minimum_predicted_length: int = 0,
):
    records = read_fasta_lengths(input_fasta)
    predictions = load_predictions(raw_table)
    input_ids = {identifier for identifier, _ in records}
    unexpected = sorted(set(predictions) - input_ids)
    if unexpected:
        raise RuntimeError(
            "Lifestyle output contains IDs absent from input vOTUs: "
            + ", ".join(unexpected[:10])
        )
    required_ids = {
        identifier for identifier, length in records if length >= minimum_predicted_length
    }
    missing = sorted(required_ids - set(predictions))
    if missing:
        raise RuntimeError(
            "Lifestyle output is missing eligible input vOTU IDs: "
            + ", ".join(missing[:10])
        )

    output_table.parent.mkdir(parents=True, exist_ok=True)
    summary_table.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output_table.with_suffix(output_table.suffix + ".tmp")
    counts = Counter()
    with temporary_output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(
            (
                "votu_id",
                "length",
                "lifestyle",
                "score",
                "method",
                "status",
                "raw_label",
            )
        )
        for identifier, length in records:
            prediction = predictions.get(identifier)
            if prediction is None:
                lifestyle, score, raw_label = "not_predicted", "NA", "NA"
                status = "below_minimum_length"
            else:
                lifestyle, score, raw_label = prediction
                if lifestyle == "not_predicted":
                    status = (
                        "below_minimum_length"
                        if length < minimum_predicted_length
                        else "no_prediction"
                    )
                else:
                    status = (
                        "uncertain"
                        if lifestyle.startswith("uncertain_")
                        else "predicted"
                    )
            counts[lifestyle] += 1
            counts[f"status:{status}"] += 1
            writer.writerow(
                (identifier, length, lifestyle, score, method, status, raw_label)
            )
    temporary_output.replace(output_table)

    temporary_summary = summary_table.with_suffix(summary_table.suffix + ".tmp")
    with temporary_summary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(("category", "name", "count"))
        writer.writerow(("overall", "input_votus", len(records)))
        writer.writerow(("overall", "raw_predictions", len(predictions)))
        for name, count in sorted(counts.items()):
            category = "status" if name.startswith("status:") else "lifestyle"
            label = name[len("status:"):] if name.startswith("status:") else name
            writer.writerow((category, label, count))
    temporary_summary.replace(summary_table)
    return len(records), len(predictions)


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-votus", required=True, type=Path)
    parser.add_argument("--raw-table", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--method", required=True, choices=("deephage", "phatyp"))
    parser.add_argument("--minimum-predicted-length", type=int, default=0)
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    if args.minimum_predicted_length < 0:
        raise ValueError("minimum predicted length cannot be negative")
    input_count, prediction_count = normalize_predictions(
        args.input_votus,
        args.raw_table,
        args.output,
        args.summary,
        args.method,
        args.minimum_predicted_length,
    )
    print(f"Input vOTUs: {input_count}")
    print(f"Raw lifestyle predictions: {prediction_count}")
    print(f"Canonical lifestyle table: {args.output}")
    print(f"Lifestyle summary: {args.summary}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
