#!/usr/bin/env python3
"""Run geNomad inside the Virome-geNomad environment."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shlex
import subprocess
import sys
import traceback


def log_event(message: str) -> None:
    timestamp = datetime.now(timezone.utc).isoformat()
    print(f"[{timestamp}] [MetaVirome][geNomad] {message}", file=sys.stderr, flush=True)


def expected_output(input_fasta: Path, output_dir: Path) -> Path:
    stem = input_fasta.stem
    return output_dir / f"{stem}_summary" / f"{stem}_virus.fna"


def parse_arguments():
    parser = argparse.ArgumentParser(description="Run geNomad end-to-end.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--db-dir", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--splits", type=int)
    parser.add_argument(
        "--taxonomy-mode",
        choices=("current-default", "lenient"),
        default="current-default",
    )
    parser.add_argument(
        "--filter-preset",
        choices=("tool-default", "conservative", "relaxed"),
        default="tool-default",
    )
    parser.add_argument("--min-score", type=float)
    parser.add_argument("--sensitivity", type=float)
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--disable-find-proviruses", action="store_true")
    parser.add_argument("--disable-nn-classification", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--keep-intermediate", action="store_true")
    return parser.parse_args()


def build_command(args) -> list:
    command = [
        "genomad",
        "end-to-end",
        str(args.input),
        str(args.out_dir),
        str(args.db_dir),
        "--threads",
        str(args.threads),
    ]
    if not getattr(args, "verbose", False):
        command.append("--quiet")
    if not getattr(args, "keep_intermediate", False):
        command.append("--cleanup")
    taxonomy_mode = getattr(args, "taxonomy_mode", "current-default")
    if taxonomy_mode == "lenient":
        command.append("--lenient-taxonomy")
    splits = getattr(args, "splits", None)
    if splits is not None:
        command.extend(["--splits", str(splits)])
    filter_preset = getattr(args, "filter_preset", "tool-default")
    if filter_preset != "tool-default":
        command.append(f"--{filter_preset}")
    min_score = getattr(args, "min_score", None)
    if min_score is not None:
        command.extend(["--min-score", str(min_score)])
    sensitivity = getattr(args, "sensitivity", None)
    if sensitivity is not None:
        command.extend(["--sensitivity", str(sensitivity)])
    for attribute, option in (
        ("restart", "--restart"),
        ("disable_find_proviruses", "--disable-find-proviruses"),
        ("disable_nn_classification", "--disable-nn-classification"),
    ):
        if getattr(args, attribute, False):
            command.append(option)
    return command


def main() -> int:
    args = parse_arguments()
    log_event(f"Wrapper started. Input FASTA: {args.input}")
    if not args.input.is_file():
        raise FileNotFoundError(f"Input FASTA does not exist: {args.input}")
    if not args.db_dir.is_dir():
        raise FileNotFoundError(f"geNomad database does not exist: {args.db_dir}")
    if args.splits is not None and args.splits < 0:
        raise ValueError("--splits cannot be negative")
    if args.min_score is not None and not 0 <= args.min_score <= 1:
        raise ValueError("--min-score must be between 0 and 1")
    if args.sensitivity is not None and args.sensitivity < 0:
        raise ValueError("--sensitivity cannot be negative")
    if args.filter_preset != "tool-default" and args.min_score is not None:
        raise ValueError("geNomad filter presets cannot be combined with --min-score")
    log_event(
        f"Input size: {args.input.stat().st_size} bytes; threads: {args.threads}; "
        f"splits: {args.splits if args.splits is not None else 'tool default'}; "
        f"filter preset: {args.filter_preset}."
    )
    log_event(f"Database directory: {args.db_dir}")
    log_event(f"Output directory: {args.out_dir}")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    command = build_command(args)
    log_event(f"Executing tool command: {shlex.join(command)}")
    result = subprocess.run(command, check=False)
    log_event(f"geNomad process return code: {result.returncode}")
    if result.returncode != 0:
        raise RuntimeError(f"geNomad failed with exit code {result.returncode}")
    output = expected_output(args.input, args.out_dir)
    if not output.is_file():
        raise RuntimeError(f"geNomad output FASTA is missing: {output}")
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
