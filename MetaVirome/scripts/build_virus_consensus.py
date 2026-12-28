#!/usr/bin/env python3
"""Build a source-contig set supported by virus-identification methods."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys
import traceback

from MetaVirome.virus_identification.consensus import build_consensus


def log_event(message: str) -> None:
    timestamp = datetime.now(timezone.utc).isoformat()
    print(f"[{timestamp}] [MetaVirome][Consensus] {message}", file=sys.stderr, flush=True)


def parse_method(value: str):
    if "=" not in value:
        raise argparse.ArgumentTypeError("method must use NAME=/path/result.fasta")
    name, path = value.split("=", 1)
    if not name or not path:
        raise argparse.ArgumentTypeError("method must use NAME=/path/result.fasta")
    return name, Path(path)


def parse_arguments():
    parser = argparse.ArgumentParser(description="Build virus call consensus.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--method", action="append", required=True, type=parse_method)
    parser.add_argument("--minimum-support", required=True, type=int)
    parser.add_argument("--result-prefix", default="consensus_2of3")
    parser.add_argument("--summary-label")
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    method_fastas = dict(args.method)
    if len(method_fastas) != len(args.method):
        raise ValueError("Each method may only be provided once.")
    log_event(f"Consensus step started. Source FASTA: {args.input}")
    log_event(f"Minimum method support: {args.minimum_support}")
    log_event(f"Result prefix: {args.result_prefix}")
    for method, path in method_fastas.items():
        size = path.stat().st_size if path.is_file() else "missing"
        log_event(f"Prediction input for {method}: {path} (size_bytes={size})")
    result = build_consensus(
        input_fasta=args.input,
        method_fastas=method_fastas,
        output_dir=args.out_dir,
        minimum_support=args.minimum_support,
        result_prefix=args.result_prefix,
        summary_label=args.summary_label,
    )
    for method in method_fastas:
        log_event(
            f"Mapping statistics for {method}: predictions="
            f"{result.method_prediction_counts[method]}, matched="
            f"{result.method_matched_counts[method]}."
        )
    log_event(f"Final selected contigs: {result.consensus_count}")
    log_event(f"Unmatched prediction records: {result.unmatched_count}")
    log_event(f"Final FASTA: {result.final_fasta}")
    log_event(f"Support matrix: {result.support_matrix}")
    log_event("Consensus step completed successfully.")
    print(f"Consensus contigs: {result.consensus_count}")
    print(f"Unmatched prediction records: {result.unmatched_count}")
    print(result.final_fasta)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        log_event(f"ERROR {type(error).__name__}: {error}")
        traceback.print_exc(file=sys.stderr)
        raise SystemExit(1)
