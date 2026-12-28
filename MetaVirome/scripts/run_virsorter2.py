#!/usr/bin/env python3
"""Run VirSorter2 inside the Virome-VirSorter2 environment."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shlex
import subprocess
import sys
import traceback


def log_event(message: str) -> None:
    timestamp = datetime.now(timezone.utc).isoformat()
    print(
        f"[{timestamp}] [MetaVirome][VirSorter2] {message}",
        file=sys.stderr,
        flush=True,
    )


def expected_output(output_dir: Path) -> Path:
    return output_dir / "pass" / "final-viral-combined.fa"


def expected_dramv_outputs(output_dir: Path):
    dramv_dir = output_dir / "pass" / "for-dramv"
    return (
        dramv_dir / "final-viral-combined-for-dramv.fa",
        dramv_dir / "viral-affi-contigs-for-dramv.tab",
    )


def parse_arguments():
    parser = argparse.ArgumentParser(description="Run VirSorter2 virus identification.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--db-dir", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--min-length", type=int, default=5000)
    parser.add_argument("--min-score", type=float, default=0.5)
    parser.add_argument("--include-groups")
    parser.add_argument("--provirus-off", action="store_true")
    parser.add_argument("--max-orf-per-seq", type=int)
    parser.add_argument("--prep-for-dramv", action="store_true")
    parser.add_argument("--viral-gene-enrich-off", action="store_true")
    parser.add_argument(
        "--keep-original-seq",
        dest="keep_original_seq",
        action="store_true",
    )
    parser.add_argument(
        "--trim-original-seq",
        dest="keep_original_seq",
        action="store_false",
    )
    parser.add_argument(
        "--remove-tmpdir",
        dest="remove_tmpdir",
        action="store_true",
    )
    parser.add_argument(
        "--keep-tmpdir",
        dest="remove_tmpdir",
        action="store_false",
    )
    parser.set_defaults(keep_original_seq=True, remove_tmpdir=True)
    return parser.parse_args()


def build_command(args) -> list:
    command = [
        "virsorter",
        "run",
        "-i",
        str(args.input),
        "-w",
        str(args.out_dir / "pass"),
        "--min-length",
        str(args.min_length),
        "--min-score",
        str(args.min_score),
        "-j",
        str(args.threads),
        "--db-dir",
        str(args.db_dir),
    ]
    if getattr(args, "keep_original_seq", True):
        command.append("--keep-original-seq")
    if getattr(args, "remove_tmpdir", True):
        command.append("--rm-tmpdir")
    include_groups = getattr(args, "include_groups", None)
    if include_groups:
        command.extend(["--include-groups", include_groups])
    if getattr(args, "provirus_off", False):
        command.append("--provirus-off")
    max_orf_per_seq = getattr(args, "max_orf_per_seq", None)
    if max_orf_per_seq is not None:
        command.extend(["--max-orf-per-seq", str(max_orf_per_seq)])
    if getattr(args, "prep_for_dramv", False):
        command.append("--prep-for-dramv")
    if getattr(args, "viral_gene_enrich_off", False):
        command.append("--viral-gene-enrich-off")
    command.append("all")
    return command


def main() -> int:
    args = parse_arguments()
    log_event(f"Wrapper started. Input FASTA: {args.input}")
    if not args.input.is_file():
        raise FileNotFoundError(f"Input FASTA does not exist: {args.input}")
    if not args.db_dir.is_dir():
        raise FileNotFoundError(
            f"VirSorter2 database does not exist: {args.db_dir}"
        )
    if args.max_orf_per_seq is not None and not args.provirus_off:
        raise ValueError("--max-orf-per-seq requires --provirus-off")
    if args.max_orf_per_seq is not None and args.max_orf_per_seq < 1:
        raise ValueError("--max-orf-per-seq must be positive")
    log_event(
        f"Input size: {args.input.stat().st_size} bytes; minimum length: "
        f"{args.min_length} bp; minimum score: {args.min_score}; threads: {args.threads}."
    )
    log_event(f"Database directory: {args.db_dir}")
    log_event(f"Output directory: {args.out_dir}")
    log_event(
        "DRAMv preparation: "
        + ("enabled" if args.prep_for_dramv else "disabled")
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    command = build_command(args)
    log_event(f"Executing tool command: {shlex.join(command)}")
    result = subprocess.run(command, check=False)
    log_event(f"VirSorter2 process return code: {result.returncode}")
    if result.returncode != 0:
        raise RuntimeError(f"VirSorter2 failed with exit code {result.returncode}")
    output = expected_output(args.out_dir)
    if not output.is_file():
        raise RuntimeError(f"VirSorter2 output FASTA is missing: {output}")
    if args.prep_for_dramv:
        missing_dramv_outputs = [
            path for path in expected_dramv_outputs(args.out_dir) if not path.is_file()
        ]
        if missing_dramv_outputs:
            missing_text = ", ".join(str(path) for path in missing_dramv_outputs)
            raise RuntimeError(f"VirSorter2 DRAMv output is missing: {missing_text}")
        for path in expected_dramv_outputs(args.out_dir):
            log_event(f"Validated DRAMv output: {path} ({path.stat().st_size} bytes)")
    log_event(f"Validated result FASTA: {output} ({output.stat().st_size} bytes)")
    log_event("Wrapper completed successfully.")
    print(output)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        log_event(f"ERROR {type(error).__name__}: {error}")
        traceback.print_exc(file=sys.stderr)
        raise SystemExit(1)
