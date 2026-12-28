#!/usr/bin/env python3
"""Apply an explicit provirus policy with auditable, one-based coordinates."""

import argparse
import csv
from pathlib import Path
import sys

try:
    from .filter_checkv_sequences import read_fasta, is_true
except ImportError:
    from filter_checkv_sequences import read_fasta, is_true


def curate(input_fasta, quality_tsv, contamination_tsv, output, mapping, summary,
           policy, minimum_length=1000, allow_empty=False):
    if policy not in ("trim", "exclude") or minimum_length < 1000:
        raise ValueError("Choose trim/exclude and a region length of at least 1000 bp")
    with quality_tsv.open(encoding="utf-8", newline="") as handle:
        quality = {row["contig_id"]: row for row in csv.DictReader(handle, delimiter="\t")}
    regions = {}
    if policy == "trim":
        with contamination_tsv.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            if not {"contig_id", "region_types", "region_coords_bp"}.issubset(reader.fieldnames or ()):
                raise ValueError("CheckV contamination.tsv lacks region types or base-pair coordinates")
            for row in reader:
                identifier = row["contig_id"]
                if identifier in regions:
                    raise ValueError("Duplicate CheckV contamination ID: " + identifier)
                regions[identifier] = row
    output.parent.mkdir(parents=True, exist_ok=True)
    mapping.parent.mkdir(parents=True, exist_ok=True)
    summary.parent.mkdir(parents=True, exist_ok=True)
    emitted, audit, seen = [], [], set()
    for header, lines in read_fasta(input_fasta):
        identifier = header.split()[0]
        sequence = "".join(lines)
        if identifier not in quality:
            raise ValueError("Missing CheckV quality record: " + identifier)
        provirus = is_true(quality[identifier]["provirus"])
        if provirus and policy == "exclude":
            audit.append(("", identifier, 1, len(sequence), len(sequence), "excluded_provirus"))
            continue
        selected = [(identifier, 1, len(sequence), "retained_whole_contig")]
        if provirus:
            row = regions.get(identifier)
            if row is None:
                raise ValueError("Missing CheckV region coordinates: " + identifier)
            if row.get("contig_length") and int(row["contig_length"]) != len(sequence):
                raise ValueError("CheckV source length differs from the FASTA: " + identifier)
            types = row["region_types"].split(",")
            coords = row["region_coords_bp"].split(",")
            if len(types) != len(coords):
                raise ValueError("CheckV region type/coordinate counts differ: " + identifier)
            selected, previous_end = [], 0
            for kind, coordinate in zip(types, coords):
                try:
                    start, end = (int(value) for value in coordinate.split("-"))
                except ValueError as error:
                    raise ValueError("Invalid CheckV coordinates for " + identifier) from error
                if not previous_end < start <= end <= len(sequence):
                    raise ValueError("Overlapping or out-of-range CheckV coordinates: " + identifier)
                previous_end = end
                if kind.strip().lower() == "viral":
                    region_id = identifier + "__provirus_" + str(len(selected) + 1)
                    selected.append((region_id, start, end, "trimmed_viral_region"))
            if not selected:
                raise ValueError("CheckV provirus has no explicit viral region: " + identifier)
        for region_id, start, end, status in selected:
            if provirus and end - start + 1 < minimum_length:
                audit.append(("", identifier, start, end, len(sequence), "below_region_minimum"))
                continue
            if region_id in seen:
                raise ValueError("Output FASTA identifier collision: " + region_id)
            seen.add(region_id)
            emitted.append((region_id, sequence[start - 1:end]))
            audit.append((region_id, identifier, start, end, len(sequence), status))
    # Publish diagnostics even when no sequence survives the requested policy.
    with mapping.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(("output_id", "source_contig_id", "start_1based", "end_1based",
                         "source_length", "status"))
        writer.writerows(audit)
    temporary = output.with_suffix(output.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for identifier, sequence in emitted:
            handle.write(">" + identifier + "\n" + sequence + "\n")
    temporary.replace(output)
    summary.write_text("metric\tvalue\npolicy\t" + policy + "\noutput_records\t"
                       + str(len(emitted)) + "\n", encoding="utf-8")
    if not emitted and not allow_empty:
        raise RuntimeError("No sequence remains after the provirus policy; inspect " + str(mapping))
    return len(emitted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--quality-tsv", required=True, type=Path)
    parser.add_argument("--contamination-tsv", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--mapping-tsv", required=True, type=Path)
    parser.add_argument("--summary-tsv", required=True, type=Path)
    parser.add_argument("--policy", choices=("trim", "exclude"), required=True)
    parser.add_argument("--minimum-length", type=int, default=1000)
    parser.add_argument("--allow-empty", action="store_true")
    args = parser.parse_args()
    count = curate(args.input, args.quality_tsv, args.contamination_tsv, args.output,
                   args.mapping_tsv, args.summary_tsv, args.policy, args.minimum_length,
                   allow_empty=args.allow_empty)
    print("Published viral records: " + str(count) + "; coordinate map: " + str(args.mapping_tsv))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print("CheckV region curation failed: " + str(error), file=sys.stderr)
        raise SystemExit(1)
