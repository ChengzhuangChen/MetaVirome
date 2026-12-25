#!/usr/bin/env python3
"""Filter viral FASTA records using configurable CheckV evidence."""

import argparse
import csv
from collections import Counter
from pathlib import Path
import sys


REQUIRED_COLUMNS = ("contig_id", "viral_genes", "host_genes", "provirus")
QUALITY_LEVELS = (
    "Complete",
    "High-quality",
    "Medium-quality",
    "Low-quality",
)


def require_nonempty_file(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"Required input file does not exist: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"Required input file is empty: {path}")


def parse_integer(value: str, field_name: str, contig_id: str) -> int:
    text = str(value).strip()
    if text in {"", "NA", "NaN", "nan", "None"}:
        return 0
    try:
        return int(float(text))
    except (TypeError, ValueError) as error:
        raise ValueError(
            f"Cannot parse {field_name} for CheckV contig {contig_id}: {value}"
        ) from error


def is_true(value: str) -> bool:
    return str(value).strip().lower() in {"yes", "y", "true", "1"}


def parse_optional_float(value: str, field_name: str, contig_id: str):
    text = str(value).strip()
    if text in {"", "NA", "NaN", "nan", "None"}:
        return None
    try:
        return float(text)
    except (TypeError, ValueError) as error:
        raise ValueError(
            f"Cannot parse {field_name} for CheckV contig {contig_id}: {value}"
        ) from error


def parse_allowed_qualities(value):
    if value is None:
        return set(QUALITY_LEVELS)
    canonical = {quality.lower(): quality for quality in QUALITY_LEVELS}
    requested = [item.strip() for item in value.split(",") if item.strip()]
    invalid = [item for item in requested if item.lower() not in canonical]
    if not requested or invalid:
        raise ValueError(
            "Allowed CheckV qualities must be a comma-separated subset of: "
            + ", ".join(QUALITY_LEVELS)
        )
    return {canonical[item.lower()] for item in requested}


def read_fasta(path: Path):
    header = None
    sequence_lines = []
    with path.open(encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, 1):
            line = raw_line.rstrip("\r\n")
            if not line:
                continue
            if line.startswith(">"):
                if header is not None:
                    yield header, sequence_lines
                header = line[1:]
                if not header.strip():
                    raise ValueError(f"Empty FASTA header at line {line_number}: {path}")
                sequence_lines = []
            else:
                if header is None:
                    raise ValueError(
                        f"FASTA sequence appears before the first header at line "
                        f"{line_number}: {path}"
                    )
                sequence_lines.append(line)
    if header is not None:
        yield header, sequence_lines


def load_quality_summary(
    path: Path,
    *,
    host_evidence_filter: bool = True,
    require_viral_genes: bool = False,
    min_completeness=None,
    remove_missing_completeness: bool = False,
    max_contamination=None,
    allowed_qualities=QUALITY_LEVELS,
):
    kept_rows = []
    removed_ids = set()
    all_ids = set()
    statistics = {
        "quality_all": Counter(),
        "quality_kept": Counter(),
        "quality_removed": Counter(),
        "remove_reason": Counter(),
    }
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if reader.fieldnames is None:
            raise ValueError(f"CheckV quality table has no header: {path}")
        missing = [name for name in REQUIRED_COLUMNS if name not in reader.fieldnames]
        if min_completeness is not None and "completeness" not in reader.fieldnames:
            missing.append("completeness")
        if max_contamination is not None and "contamination" not in reader.fieldnames:
            missing.append("contamination")
        quality_column = (
            "checkv_quality"
            if "checkv_quality" in reader.fieldnames
            else "quality" if "quality" in reader.fieldnames else None
        )
        if allowed_qualities is not None and quality_column is None:
            missing.append("checkv_quality")
        if missing:
            raise ValueError(
                "CheckV quality_summary.tsv is missing required columns: "
                + ", ".join(missing)
                + ". Existing columns: "
                + ", ".join(reader.fieldnames)
            )
        for row_number, row in enumerate(reader, 2):
            contig_id = str(row["contig_id"]).strip()
            if not contig_id:
                raise ValueError(f"Empty CheckV contig_id at row {row_number}: {path}")
            if contig_id in all_ids:
                raise ValueError(f"Duplicate CheckV contig_id: {contig_id}")
            all_ids.add(contig_id)
            quality = str(row.get("checkv_quality", row.get("quality", "NA"))).strip()
            statistics["quality_all"][quality] += 1
            viral_genes = parse_integer(row["viral_genes"], "viral_genes", contig_id)
            host_genes = parse_integer(row["host_genes"], "host_genes", contig_id)
            provirus = is_true(row["provirus"])
            removal_reasons = []
            no_viral_with_host = (
                host_evidence_filter and viral_genes == 0 and host_genes > 0
            )
            no_viral_provirus = (
                host_evidence_filter and viral_genes == 0 and provirus
            )
            if no_viral_with_host:
                removal_reasons.append("viral_genes_0_and_host_genes_gt_0")
            if no_viral_provirus:
                removal_reasons.append("viral_genes_0_and_provirus_yes")
            if require_viral_genes and viral_genes == 0:
                removal_reasons.append("viral_genes_0")
            if allowed_qualities is not None and quality not in allowed_qualities:
                removal_reasons.append("checkv_quality_not_allowed")
            if min_completeness is not None:
                completeness = parse_optional_float(
                    row["completeness"], "completeness", contig_id
                )
                if completeness is None and remove_missing_completeness:
                    removal_reasons.append("completeness_missing")
                elif completeness is not None and completeness < min_completeness:
                    removal_reasons.append("completeness_below_threshold")
            if max_contamination is not None:
                contamination = parse_optional_float(
                    row["contamination"], "contamination", contig_id
                )
                if contamination is not None and contamination > max_contamination:
                    removal_reasons.append("contamination_above_threshold")

            if removal_reasons:
                removed_ids.add(contig_id)
                statistics["quality_removed"][quality] += 1
                for reason in removal_reasons:
                    statistics["remove_reason"][reason] += 1
            else:
                kept_rows.append(row)
                statistics["quality_kept"][quality] += 1
    statistics["total_checkv_rows"] = len(all_ids)
    statistics["kept_rows"] = len(kept_rows)
    statistics["removed_rows"] = len(removed_ids)
    return reader.fieldnames, kept_rows, removed_ids, all_ids, statistics


def filter_fasta(input_path: Path, output_path: Path, removed_ids, checkv_ids):
    total = 0
    kept = 0
    fasta_ids = set()
    with output_path.open("w", encoding="utf-8") as output_handle:
        for header, sequence_lines in read_fasta(input_path):
            contig_id = header.strip().split()[0]
            if contig_id in fasta_ids:
                raise ValueError(f"Duplicate input FASTA identifier: {contig_id}")
            fasta_ids.add(contig_id)
            total += 1
            # A sequence without a CheckV record must never pass downstream
            # filtering. The caller reports the identifier mismatch and stops
            # the workflow after all diagnostic files have been written.
            if contig_id in removed_ids or contig_id not in checkv_ids:
                continue
            if not sequence_lines:
                raise ValueError(f"Input FASTA record has no sequence: {contig_id}")
            kept += 1
            output_handle.write(f">{header}\n")
            for line in sequence_lines:
                output_handle.write(line + "\n")
    return total, kept, fasta_ids


def write_quality_table(path: Path, fieldnames, rows) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
            delimiter="\t",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def write_summary(path: Path, statistics, missing_in_fasta, missing_in_checkv) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(("category", "name", "count"))
        for key in (
            "total_checkv_rows",
            "kept_rows",
            "removed_rows",
            "total_fasta_records",
            "kept_fasta_records",
            "removed_fasta_records",
            "fasta_records_excluded_without_checkv",
            "filtered_quality_rows_written",
        ):
            writer.writerow(("overall", key, statistics[key]))
        writer.writerow(("identifier_check", "checkv_ids_missing_in_fasta", len(missing_in_fasta)))
        writer.writerow(("identifier_check", "fasta_ids_missing_in_checkv", len(missing_in_checkv)))
        for category in (
            "quality_all",
            "quality_kept",
            "quality_removed",
            "remove_reason",
        ):
            for name, count in sorted(statistics[category].items()):
                writer.writerow((category, name, count))


def parse_arguments():
    parser = argparse.ArgumentParser(
        description=(
            "Apply the legacy host-evidence rule and optional quality filters "
            "to CheckV quality_summary.tsv fields."
        )
    )
    parser.add_argument("--quality-tsv", required=True, type=Path)
    parser.add_argument("--input-fasta", required=True, type=Path)
    parser.add_argument("--output-fasta", required=True, type=Path)
    parser.add_argument("--output-quality-tsv", required=True, type=Path)
    parser.add_argument("--removed-ids", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--no-host-evidence-filter", action="store_true")
    parser.add_argument("--require-viral-genes", action="store_true")
    parser.add_argument("--min-completeness", type=float)
    parser.add_argument("--remove-missing-completeness", action="store_true")
    parser.add_argument("--max-contamination", type=float)
    parser.add_argument("--allowed-qualities")
    parser.add_argument("--allow-empty", action="store_true",
                        help="Publish a valid zero-result filter outcome for workflow orchestration.")
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    require_nonempty_file(args.quality_tsv)
    require_nonempty_file(args.input_fasta)
    for name, value in (
        ("minimum completeness", args.min_completeness),
        ("maximum contamination", args.max_contamination),
    ):
        if value is not None and not 0 <= value <= 100:
            raise ValueError(f"CheckV {name} must be between 0 and 100")
    if args.remove_missing_completeness and args.min_completeness is None:
        raise ValueError(
            "--remove-missing-completeness requires --min-completeness"
        )
    allowed_qualities = parse_allowed_qualities(args.allowed_qualities)
    for path in (
        args.output_fasta,
        args.output_quality_tsv,
        args.removed_ids,
        args.summary,
    ):
        path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames, kept_rows, removed_ids, checkv_ids, statistics = (
        load_quality_summary(
            args.quality_tsv,
            host_evidence_filter=not args.no_host_evidence_filter,
            require_viral_genes=args.require_viral_genes,
            min_completeness=args.min_completeness,
            remove_missing_completeness=args.remove_missing_completeness,
            max_contamination=args.max_contamination,
            allowed_qualities=allowed_qualities,
        )
    )
    total_fasta, kept_fasta, fasta_ids = filter_fasta(
        args.input_fasta,
        args.output_fasta,
        removed_ids,
        checkv_ids,
    )
    missing_in_fasta = sorted(checkv_ids - fasta_ids)
    missing_in_checkv = sorted(fasta_ids - checkv_ids)
    retained_quality_rows = [
        row for row in kept_rows if str(row["contig_id"]).strip() in fasta_ids
    ]
    removed_fasta_ids = removed_ids & fasta_ids

    # Always publish the audit files before raising a terminal validation
    # error. This makes empty-result and identifier-mismatch failures
    # diagnosable from the step log and its companion reports.
    write_quality_table(args.output_quality_tsv, fieldnames, retained_quality_rows)
    args.removed_ids.write_text(
        "".join(f"{contig_id}\n" for contig_id in sorted(removed_fasta_ids)),
        encoding="utf-8",
    )
    statistics["total_fasta_records"] = total_fasta
    statistics["kept_fasta_records"] = kept_fasta
    statistics["removed_fasta_records"] = len(removed_fasta_ids)
    statistics["fasta_records_excluded_without_checkv"] = len(missing_in_checkv)
    statistics["filtered_quality_rows_written"] = len(retained_quality_rows)
    write_summary(args.summary, statistics, missing_in_fasta, missing_in_checkv)

    print("MetaVirome CheckV filter audit files were written.")
    print(
        "CheckV host-evidence filter: "
        f"{'disabled' if args.no_host_evidence_filter else 'enabled'}"
    )
    print(f"Require at least one viral gene: {args.require_viral_genes}")
    print(f"Minimum completeness: {args.min_completeness}")
    print(f"Remove missing completeness: {args.remove_missing_completeness}")
    print(f"Maximum contamination: {args.max_contamination}")
    print(
        "Allowed CheckV qualities: "
        + (", ".join(sorted(allowed_qualities)) if allowed_qualities else "all")
    )
    print(f"Input FASTA records: {total_fasta}")
    print(f"Retained FASTA records: {kept_fasta}")
    print(f"Removed by CheckV filters: {len(removed_fasta_ids)}")
    print(f"Excluded without CheckV records: {len(missing_in_checkv)}")
    print(f"Filtered FASTA: {args.output_fasta}")
    print(f"Filtered CheckV table: {args.output_quality_tsv}")
    print(f"Removed ID list: {args.removed_ids}")
    print(f"Filter summary: {args.summary}")
    if missing_in_fasta:
        print(
            f"ERROR: {len(missing_in_fasta)} CheckV IDs were absent from the FASTA: "
            + ", ".join(missing_in_fasta[:10])
            + (" ..." if len(missing_in_fasta) > 10 else ""),
            file=sys.stderr,
        )
    if missing_in_checkv:
        print(
            f"ERROR: {len(missing_in_checkv)} FASTA IDs were absent from CheckV "
            "output and were excluded from the filtered FASTA: "
            + ", ".join(missing_in_checkv[:10])
            + (" ..." if len(missing_in_checkv) > 10 else ""),
            file=sys.stderr,
        )
    if missing_in_fasta or missing_in_checkv:
        raise RuntimeError(
            "Input FASTA and CheckV quality_summary.tsv identifiers do not match. "
            "MMseqs2 clustering was not started. Review filter_summary.tsv and "
            "the checkv_filter step log."
        )
    if total_fasta == 0:
        raise ValueError(f"Input FASTA contains no records: {args.input_fasta}")
    if kept_fasta == 0 and not getattr(args, "allow_empty", False):
        raise RuntimeError(
            "The CheckV filter removed every input sequence; MMseqs2 clustering "
            "was not started. The filtered quality table, removed ID list, and "
            "filter summary were written successfully for diagnosis."
        )
    if len(retained_quality_rows) != kept_fasta:
        raise RuntimeError(
            "Retained CheckV rows and retained FASTA records differ after strict "
            "identifier validation. Review filter_summary.tsv."
        )
    print("MetaVirome CheckV evidence filtering completed successfully.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
